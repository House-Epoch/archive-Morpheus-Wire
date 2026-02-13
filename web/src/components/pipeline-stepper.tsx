"use client";

import { useEffect, useState, useCallback } from "react";
import { useAppStore, type Project } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import { cn } from "@/lib/utils";
import {
  FileText,
  Globe,
  Clapperboard,
  Film,
  Check,
  ArrowRight,
  ChevronUp,
  ChevronDown,
  MapPin,
  Loader2,
  Sparkles,
} from "lucide-react";

const PIPELINE_STAGES = [
  { key: "has_pitch" as const, label: "Pitch", icon: FileText, action: "Ingest a pitch document", tab: "write" as const },
  { key: "has_world_config" as const, label: "World Bible", icon: Globe, action: "Build world bible", tab: "world" as const },
  { key: "has_script" as const, label: "Outline", icon: FileText, action: "Generate outline", tab: "world" as const },
  { key: "has_visual_script" as const, label: "Director", icon: Clapperboard, action: "Run director pipeline", tab: "produce" as const },
  { key: "has_storyboard" as const, label: "Storyboard", icon: Film, action: "Generate storyboard", tab: "produce" as const },
];

export function PipelineStepper() {
  const {
    currentProject,
    pipelineStepperMinimized,
    setPipelineStepperMinimized,
    updateProjectPipelineState,
    setWorkspaceMode,
    pipelineProcesses,
  } = useAppStore();

  const [isLoading, setIsLoading] = useState(false);
  const [hasLoaded, setHasLoaded] = useState(false);

  // Fetch pipeline state for this project
  const fetchPipelineState = useCallback(async () => {
    if (!currentProject?.id) return;
    setIsLoading(true);
    try {
      const projects = await fetchAPI<Array<{
        id: string;
        has_pitch: boolean;
        has_world_config: boolean;
        has_script: boolean;
        has_visual_script: boolean;
        has_storyboard: boolean;
      }>>("/api/projects");
      const match = projects.find((p) => p.id === currentProject.id);
      if (match) {
        updateProjectPipelineState({
          has_pitch: match.has_pitch,
          has_world_config: match.has_world_config,
          has_script: match.has_script,
          has_visual_script: match.has_visual_script,
          has_storyboard: match.has_storyboard,
        });
      }
    } catch {
      // Silently fail - pipeline state is best-effort
    } finally {
      setIsLoading(false);
      setHasLoaded(true);
    }
  }, [currentProject?.id, updateProjectPipelineState]);

  // Fetch on mount and when project changes
  useEffect(() => {
    setHasLoaded(false);
    fetchPipelineState();
  }, [fetchPipelineState]);

  // Refresh when a pipeline process completes
  useEffect(() => {
    const completedCount = pipelineProcesses.filter(
      (p) => p.status === "complete"
    ).length;
    if (completedCount > 0 && hasLoaded) {
      fetchPipelineState();
    }
  }, [pipelineProcesses.filter((p) => p.status === "complete").length]);

  // Don't render if no project
  if (!currentProject) return null;

  const stages = PIPELINE_STAGES.map((stage) => ({
    ...stage,
    done: currentProject[stage.key] ?? false,
  }));

  const completedCount = stages.filter((s) => s.done).length;
  const totalCount = stages.length;
  const nextStage = stages.find((s) => !s.done);
  const allComplete = !nextStage;
  const hasAnyRunning = pipelineProcesses.some(
    (p) => p.status === "running" || p.status === "initializing"
  );

  // Minimized pill view
  if (pipelineStepperMinimized) {
    return (
      <button
        onClick={() => setPipelineStepperMinimized(false)}
        className={cn(
          "fixed bottom-4 left-1/2 -translate-x-1/2 z-30",
          "flex items-center gap-2 px-4 py-2 rounded-full",
          "bg-card/95 backdrop-blur border border-border shadow-lg",
          "hover:border-primary/50 hover:shadow-xl transition-all",
          "animate-slide-up",
        )}
      >
        <MapPin className="h-3.5 w-3.5 text-primary" />
        <span className="text-xs font-medium">
          Step {completedCount + (allComplete ? 0 : 1)}/{totalCount}
        </span>
        <span className="text-xs text-muted-foreground">
          {allComplete ? "Pipeline complete" : nextStage?.label}
        </span>
        {hasAnyRunning && (
          <Loader2 className="h-3 w-3 animate-spin text-primary" />
        )}
        <ChevronUp className="h-3 w-3 text-muted-foreground" />
      </button>
    );
  }

  // Full expanded widget
  return (
    <div
      className={cn(
        "fixed bottom-4 left-1/2 -translate-x-1/2 z-30",
        "w-[400px] max-w-[calc(100vw-2rem)]",
        "bg-card/95 backdrop-blur border border-border rounded-xl shadow-2xl",
        "animate-slide-up",
      )}
    >
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-border">
        <div className="flex items-center gap-2">
          <MapPin className="h-3.5 w-3.5 text-primary" />
          <span className="text-xs font-semibold">Pipeline Progress</span>
          <span className="text-[10px] px-1.5 py-0.5 bg-secondary rounded-full text-muted-foreground">
            {completedCount}/{totalCount}
          </span>
        </div>
        <button
          onClick={() => setPipelineStepperMinimized(true)}
          className="p-1 hover:bg-secondary rounded transition-colors"
          title="Minimize"
        >
          <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
        </button>
      </div>

      {/* Progress bar */}
      <div className="px-4 pt-2">
        <div className="h-1 bg-secondary rounded-full overflow-hidden">
          <div
            className={cn(
              "h-full rounded-full transition-all duration-700",
              allComplete ? "bg-green-500" : "bg-primary"
            )}
            style={{ width: `${(completedCount / totalCount) * 100}%` }}
          />
        </div>
      </div>

      {/* Steps */}
      <div className="px-3 py-2 space-y-0.5">
        {stages.map((stage, i) => {
          const Icon = stage.icon;
          const isNext = nextStage?.key === stage.key;
          const isRunning = hasAnyRunning && isNext;

          return (
            <button
              key={stage.key}
              onClick={() => {
                if (stage.done || isNext) {
                  setWorkspaceMode(stage.tab);
                }
              }}
              disabled={!stage.done && !isNext}
              className={cn(
                "w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-md text-left transition-all",
                stage.done && "hover:bg-secondary/50 cursor-pointer",
                isNext && "bg-primary/5 hover:bg-primary/10 cursor-pointer",
                !stage.done && !isNext && "opacity-40 cursor-not-allowed",
              )}
            >
              {/* Status icon */}
              <div
                className={cn(
                  "w-6 h-6 rounded-full flex items-center justify-center shrink-0 transition-all",
                  stage.done && "bg-green-500/20",
                  isNext && "bg-primary/20 ring-2 ring-primary/30",
                  !stage.done && !isNext && "bg-secondary",
                )}
              >
                {isRunning ? (
                  <Loader2 className="h-3 w-3 animate-spin text-primary" />
                ) : stage.done ? (
                  <Check className="h-3 w-3 text-green-400" />
                ) : isNext ? (
                  <ArrowRight className="h-3 w-3 text-primary" />
                ) : (
                  <Icon className="h-3 w-3 text-muted-foreground" />
                )}
              </div>

              {/* Label */}
              <span
                className={cn(
                  "text-xs flex-1",
                  stage.done && "text-muted-foreground",
                  isNext && "text-foreground font-medium",
                  !stage.done && !isNext && "text-muted-foreground",
                )}
              >
                {stage.label}
              </span>

              {/* Action hint for current step */}
              {isNext && !isRunning && (
                <span className="text-[10px] text-primary flex items-center gap-1">
                  <Sparkles className="h-2.5 w-2.5" />
                  {stage.action}
                </span>
              )}
              {isRunning && (
                <span className="text-[10px] text-primary">Processing...</span>
              )}
              {stage.done && (
                <Check className="h-3 w-3 text-green-400/50" />
              )}
            </button>
          );
        })}
      </div>

      {/* Complete state */}
      {allComplete && (
        <div className="px-4 pb-3 pt-1">
          <div className="flex items-center justify-center gap-2 py-2 bg-green-500/10 rounded-lg border border-green-500/20">
            <Check className="h-4 w-4 text-green-400" />
            <span className="text-xs font-medium text-green-400">
              All pipeline stages complete
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
