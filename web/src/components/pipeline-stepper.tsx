"use client";

import { useEffect, useState, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import { cn } from "@/lib/utils";
import {
  FileText,
  Globe,
  Clapperboard,
  Film,
  Check,
  ArrowRight,
  MapPin,
  Loader2,
} from "lucide-react";

const PIPELINE_STAGES = [
  { key: "has_pitch" as const, label: "Pitch", icon: FileText, tab: "write" as const },
  { key: "has_world_config" as const, label: "World", icon: Globe, tab: "world" as const },
  { key: "has_script" as const, label: "Outline", icon: FileText, tab: "world" as const },
  { key: "has_visual_script" as const, label: "Director", icon: Clapperboard, tab: "produce" as const },
  { key: "has_storyboard" as const, label: "Storyboard", icon: Film, tab: "produce" as const },
];

export function PipelineStepper({ sidebarOpen }: { sidebarOpen: boolean }) {
  const {
    currentProject,
    updateProjectPipelineState,
    setWorkspaceMode,
    pipelineProcesses,
  } = useAppStore();

  const [hasLoaded, setHasLoaded] = useState(false);

  // Fetch pipeline state for this project
  const fetchPipelineState = useCallback(async () => {
    if (!currentProject?.id) return;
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

  // Collapsed sidebar: vertical dots showing progress
  if (!sidebarOpen) {
    return (
      <div className="border-t border-border p-2 space-y-1">
        {/* Progress indicator */}
        <div className="flex flex-col items-center gap-1 py-1">
          <MapPin className={cn("h-3.5 w-3.5", allComplete ? "text-green-400" : "text-primary")} />
          <span className="text-[9px] text-muted-foreground font-medium">
            {completedCount}/{totalCount}
          </span>
        </div>
        {/* Dot indicators */}
        <div className="flex flex-col items-center gap-1">
          {stages.map((stage) => {
            const isNext = nextStage?.key === stage.key;
            const isRunning = hasAnyRunning && isNext;
            return (
              <button
                key={stage.key}
                onClick={() => {
                  if (stage.done || isNext) setWorkspaceMode(stage.tab);
                }}
                disabled={!stage.done && !isNext}
                className="group relative"
                title={stage.label}
              >
                {isRunning ? (
                  <Loader2 className="h-2.5 w-2.5 animate-spin text-primary" />
                ) : (
                  <div
                    className={cn(
                      "w-2 h-2 rounded-full transition-all",
                      stage.done && "bg-green-500",
                      isNext && "bg-primary ring-2 ring-primary/30",
                      !stage.done && !isNext && "bg-muted-foreground/30",
                    )}
                  />
                )}
              </button>
            );
          })}
        </div>
      </div>
    );
  }

  // Expanded sidebar: full step list
  return (
    <div className="border-t border-border">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2">
        <div className="flex items-center gap-1.5">
          <MapPin className={cn("h-3 w-3", allComplete ? "text-green-400" : "text-primary")} />
          <span className="text-[10px] font-semibold text-muted-foreground uppercase tracking-wider">
            Pipeline
          </span>
        </div>
        <span className="text-[10px] text-muted-foreground">
          {completedCount}/{totalCount}
        </span>
      </div>

      {/* Progress bar */}
      <div className="px-3 pb-1.5">
        <div className="h-0.5 bg-secondary rounded-full overflow-hidden">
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
      <div className="px-2 pb-2 space-y-0.5">
        {stages.map((stage) => {
          const Icon = stage.icon;
          const isNext = nextStage?.key === stage.key;
          const isRunning = hasAnyRunning && isNext;

          return (
            <button
              key={stage.key}
              onClick={() => {
                if (stage.done || isNext) setWorkspaceMode(stage.tab);
              }}
              disabled={!stage.done && !isNext}
              className={cn(
                "w-full flex items-center gap-2 px-2 py-1 rounded text-left transition-all",
                stage.done && "hover:bg-secondary/50 cursor-pointer",
                isNext && "bg-primary/5 hover:bg-primary/10 cursor-pointer",
                !stage.done && !isNext && "opacity-35 cursor-not-allowed",
              )}
            >
              {/* Status icon */}
              <div
                className={cn(
                  "w-5 h-5 rounded-full flex items-center justify-center shrink-0",
                  stage.done && "bg-green-500/20",
                  isNext && "bg-primary/20 ring-1.5 ring-primary/30",
                  !stage.done && !isNext && "bg-secondary",
                )}
              >
                {isRunning ? (
                  <Loader2 className="h-2.5 w-2.5 animate-spin text-primary" />
                ) : stage.done ? (
                  <Check className="h-2.5 w-2.5 text-green-400" />
                ) : isNext ? (
                  <ArrowRight className="h-2.5 w-2.5 text-primary" />
                ) : (
                  <Icon className="h-2.5 w-2.5 text-muted-foreground" />
                )}
              </div>

              {/* Label */}
              <span
                className={cn(
                  "text-[11px] flex-1",
                  stage.done && "text-muted-foreground",
                  isNext && "text-foreground font-medium",
                  !stage.done && !isNext && "text-muted-foreground",
                )}
              >
                {stage.label}
              </span>

              {isRunning && (
                <span className="text-[9px] text-primary">...</span>
              )}
              {stage.done && (
                <Check className="h-2.5 w-2.5 text-green-400/50" />
              )}
            </button>
          );
        })}
      </div>

      {/* Complete state */}
      {allComplete && (
        <div className="px-2 pb-2">
          <div className="flex items-center justify-center gap-1.5 py-1.5 bg-green-500/10 rounded border border-green-500/20">
            <Check className="h-3 w-3 text-green-400" />
            <span className="text-[10px] font-medium text-green-400">
              Complete
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
