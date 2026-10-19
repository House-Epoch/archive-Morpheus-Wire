"use client";

import { useEffect, useRef, useState, useCallback, useMemo } from "react";
import { useAppStore, PipelineProcess, PipelineStage } from "@/lib/store";
import { cn, fetchAPI } from "@/lib/utils";
import { toast } from "@/components/toast";
import {
  Loader2,
  CheckCircle,
  XCircle,
  X,
  StopCircle,
  Ban,
  Settings,
  Sparkles,
  AlertCircle,
  Info,
} from "lucide-react";

// ── Helpers ──────────────────────────────────────────────────────────────────

const formatDuration = (start: Date | string, end?: Date | string) => {
  const endTime = end ? new Date(end as string).getTime() : Date.now();
  const duration = Math.floor((endTime - new Date(start as string).getTime()) / 1000);
  if (duration < 60) return `${duration}s`;
  const mins = Math.floor(duration / 60);
  const secs = duration % 60;
  return `${mins}m ${secs}s`;
};

const getStatusIcon = (status: PipelineStage, className = "h-4.5 w-4.5") => {
  switch (status) {
    case "initializing":
      return <Settings className={cn(className, "text-blue-400 animate-spin")} />;
    case "running":
      return <Loader2 className={cn(className, "text-primary animate-spin")} />;
    case "complete":
      return <CheckCircle className={cn(className, "text-green-400")} />;
    case "error":
      return <XCircle className={cn(className, "text-red-400")} />;
    case "cancelled":
      return <Ban className={cn(className, "text-yellow-400")} />;
    default:
      return <Loader2 className={cn(className, "text-muted-foreground")} />;
  }
};

// ── Compact Job Item (sidebar-width) ─────────────────────────────────────────

function JobItem({
  process,
  onDismiss,
  fadingOut,
  completing,
  expanded,
  highlighted,
  onHighlightEnd,
}: {
  process: PipelineProcess;
  onDismiss: (id: string) => void;
  fadingOut: boolean;
  completing: boolean;
  expanded: boolean;
  highlighted: boolean;
  onHighlightEnd: () => void;
}) {
  const { cancelProcess, addProcessLog, currentProject } = useAppStore();
  const [cancelling, setCancelling] = useState(false);
  const [pinging, setPinging] = useState(false);
  const itemRef = useRef<HTMLDivElement>(null);

  // Trigger ping animation when highlighted
  useEffect(() => {
    if (highlighted) {
      setPinging(true);
      // Scroll into view
      itemRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      // Clear highlight after animation completes
      const timer = setTimeout(() => {
        setPinging(false);
        onHighlightEnd();
      }, 600);
      return () => clearTimeout(timer);
    }
  }, [highlighted, onHighlightEnd]);

  const isActive = process.status === "running" || process.status === "initializing";

  const handleCancel = async (e: React.MouseEvent) => {
    e.stopPropagation();
    if (!currentProject || cancelling) return;
    setCancelling(true);
    try {
      const cancelId = process.backendId || process.id;
      await fetchAPI(`/api/pipelines/cancel/${cancelId}`, { method: "POST" });
      addProcessLog(process.id, "Cancellation requested...", "warning");
    } catch {
      addProcessLog(process.id, "Cancellation requested (local)", "warning");
    }
    cancelProcess(process.id);
    setCancelling(false);
  };

  // Collapsed sidebar — just show the status icon
  if (!expanded) {
    return (
      <div
        ref={itemRef}
        className={cn(
          "flex items-center justify-center py-2 transition-all duration-300",
          fadingOut && "opacity-0",
          completing && "animate-job-complete-out",
          pinging && "animate-job-ping",
        )}
        title={`${process.name} — ${isActive ? `${Math.round(process.progress * 100)}%` : process.status}`}
      >
        {getStatusIcon(process.status, "h-5 w-5")}
      </div>
    );
  }

  // Expanded sidebar — full spacious card
  return (
    <div
      ref={itemRef}
      className={cn(
        "rounded-lg overflow-hidden transition-all duration-300",
        fadingOut && "opacity-0 scale-95",
        completing && "animate-job-complete-out",
        isActive && "bg-primary/5",
        process.status === "complete" && "bg-green-500/5",
        process.status === "error" && "bg-red-500/5",
        process.status === "cancelled" && "bg-yellow-500/5",
        pinging && "animate-job-ping ring-1 ring-primary/40",
      )}
    >
      {/* Name row */}
      <div className="flex items-center gap-2.5 px-3 py-3">
        {getStatusIcon(process.status, "h-4 w-4 shrink-0")}
        <span className="text-[13px] font-medium flex-1 truncate">{process.name}</span>

        {/* Percentage or duration */}
        {isActive ? (
          <span className="text-xs text-muted-foreground tabular-nums shrink-0">
            {Math.round(process.progress * 100)}%
          </span>
        ) : (
          <span className="text-xs text-muted-foreground shrink-0">
            {formatDuration(process.startTime, process.endTime)}
          </span>
        )}

        {/* Cancel / Dismiss */}
        {isActive ? (
          <button
            onClick={handleCancel}
            disabled={cancelling}
            className="p-1 hover:bg-red-500/20 rounded transition-colors shrink-0"
            title="Cancel"
          >
            {cancelling ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-red-400" />
            ) : (
              <StopCircle className="h-3.5 w-3.5 text-muted-foreground hover:text-red-400" />
            )}
          </button>
        ) : (
          <button
            onClick={(e) => {
              e.stopPropagation();
              onDismiss(process.id);
            }}
            className="p-1 hover:bg-secondary rounded transition-colors shrink-0"
            title="Dismiss"
          >
            <X className="h-3.5 w-3.5 text-muted-foreground" />
          </button>
        )}
      </div>

      {/* Progress bar for active */}
      {isActive && (
        <div className="px-3 pb-3">
          {/* Stage hint */}
          {process.currentStage && (
            <div className="text-[11px] text-muted-foreground truncate mb-1.5 leading-snug">
              {process.currentStage}
              {process.currentItem && ` \u2192 ${process.currentItem}`}
            </div>
          )}
          <div className="h-2 bg-secondary rounded-full overflow-hidden">
            <div
              className="h-full bg-primary rounded-full transition-all duration-300"
              style={{ width: `${process.progress * 100}%` }}
            />
          </div>
        </div>
      )}

      {/* Error hint */}
      {process.status === "error" && process.error && (
        <div className="px-3 pb-3">
          <p className="text-[11px] text-red-400 line-clamp-2">{process.error}</p>
        </div>
      )}
    </div>
  );
}

// ── Sidebar Job Stack (embedded in sidebar) ──────────────────────────────────

export function SidebarJobStack({ sidebarOpen }: { sidebarOpen: boolean }) {
  const {
    pipelineProcesses,
    updatePipelineProcess,
    addProcessLog,
    removeProcess,
    clearCompletedProcesses,
    _hasHydrated,
    pendingEntityConfirmation,
    currentProject,
    setEntityConfirmationOpen,
    highlightedProcessId,
    setHighlightedProcessId,
  } = useAppStore();

  const pollingRefs = useRef<Map<string, NodeJS.Timeout>>(new Map());
  const autoRemoveRefs = useRef<Map<string, NodeJS.Timeout>>(new Map());
  const [fadingIds, setFadingIds] = useState<Set<string>>(new Set());
  const [completingIds, setCompletingIds] = useState<Set<string>>(new Set());

  // ── Polling logic ──

  const resumePolling = useCallback(
    (processId: string, backendId: string) => {
      const existingProcess = useAppStore.getState().pipelineProcesses.find((p) => p.id === processId);
      let lastLogIndex = existingProcess?.logs?.length ?? 0;

      const poll = async () => {
        try {
          const status = await fetchAPI<{
            status: string;
            progress: number;
            message: string;
            logs: string[];
            current_stage?: string;
            current_item?: string;
            total_items?: number;
            completed_items?: number;
            stages?: Array<{ name: string; status: string; message?: string }>;
          }>(`/api/pipelines/status/${backendId}`);

          const updates: Partial<PipelineProcess> = {
            progress: status.progress || 0,
          };

          if (status.current_stage !== undefined) updates.currentStage = status.current_stage;
          if (status.current_item !== undefined) updates.currentItem = status.current_item;
          if (status.total_items !== undefined) updates.totalItems = status.total_items;
          if (status.completed_items !== undefined) updates.completedItems = status.completed_items;
          if (status.stages && status.stages.length > 0) {
            updates.stages = status.stages.map((s) => ({
              name: s.name,
              status: s.status as PipelineStage,
              message: s.message,
            }));
          }

          updatePipelineProcess(processId, updates);

          // Add only NEW logs
          const newLogs = status.logs || [];
          if (newLogs.length > lastLogIndex) {
            const addedLogs = newLogs.slice(lastLogIndex);
            addedLogs.forEach((log) => {
              const type =
                log.includes("[OK]") || log.includes("complete") || log.includes("\u2713")
                  ? ("success" as const)
                  : log.includes("Error") || log.includes("failed")
                    ? ("error" as const)
                    : log.includes("\u26a0")
                      ? ("warning" as const)
                      : ("info" as const);
              addProcessLog(processId, log, type);
            });
            lastLogIndex = newLogs.length;
          }

          if (status.status === "complete") {
            pollingRefs.current.delete(processId);
            updatePipelineProcess(processId, {
              status: "complete",
              progress: 1,
              endTime: new Date(),
              currentStage: undefined,
              currentItem: undefined,
            });
            const proc = useAppStore.getState().pipelineProcesses.find((p) => p.id === processId);
            toast.success(`${proc?.name || "Pipeline"} complete`);
            scheduleAutoRemove(processId, 4000);
          } else if (status.status === "error" || status.status === "failed") {
            pollingRefs.current.delete(processId);
            updatePipelineProcess(processId, {
              status: "error",
              error: status.message,
              endTime: new Date(),
            });
            const proc = useAppStore.getState().pipelineProcesses.find((p) => p.id === processId);
            toast.error(`${proc?.name || "Pipeline"} failed`, status.message);
          } else if (status.status === "cancelled") {
            pollingRefs.current.delete(processId);
            updatePipelineProcess(processId, {
              status: "cancelled",
              endTime: new Date(),
            });
            scheduleAutoRemove(processId, 3000);
          } else {
            pollingRefs.current.set(processId, setTimeout(poll, 2000));
          }
        } catch (e) {
          pollingRefs.current.delete(processId);
          addProcessLog(processId, `Lost connection to backend: ${e}`, "error");
          updatePipelineProcess(processId, {
            status: "error",
            error: "Lost connection to backend",
            endTime: new Date(),
          });
        }
      };

      poll();
    },
    [updatePipelineProcess, addProcessLog],
  );

  const scheduleAutoRemove = useCallback(
    (processId: string, delay: number) => {
      if (autoRemoveRefs.current.has(processId)) {
        clearTimeout(autoRemoveRefs.current.get(processId));
      }
      autoRemoveRefs.current.set(
        processId,
        setTimeout(() => {
          // Check if this is the only/last completed process — if so, keep it visible
          const processes = useAppStore.getState().pipelineProcesses;
          const completedProcesses = processes.filter(
            (p) => p.status === "complete" || p.status === "cancelled",
          );
          // Find the most recently completed process (by endTime)
          const latestCompleted = completedProcesses.reduce<PipelineProcess | null>((latest, p) => {
            if (!latest) return p;
            const latestEnd = latest.endTime ? new Date(latest.endTime as unknown as string).getTime() : 0;
            const pEnd = p.endTime ? new Date(p.endTime as unknown as string).getTime() : 0;
            return pEnd > latestEnd ? p : latest;
          }, null);

          // If this process is the latest completed, don't auto-remove it
          if (latestCompleted?.id === processId) {
            autoRemoveRefs.current.delete(processId);
            return;
          }

          // Start the enlarge + fade animation
          setCompletingIds((prev) => new Set(prev).add(processId));
          // After animation completes (1.5s), remove from DOM
          setTimeout(() => {
            removeProcess(processId);
            setCompletingIds((prev) => {
              const next = new Set(prev);
              next.delete(processId);
              return next;
            });
            setFadingIds((prev) => {
              const next = new Set(prev);
              next.delete(processId);
              return next;
            });
            autoRemoveRefs.current.delete(processId);
          }, 1500);
        }, delay),
      );
    },
    [removeProcess],
  );

  // When a new process completes, auto-clear older completed ones (keep only the latest)
  const prevCompletedRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    const completedProcesses = pipelineProcesses.filter(
      (p) => p.status === "complete" || p.status === "cancelled",
    );
    const completedIds = new Set(completedProcesses.map((p) => p.id));
    const prevCompleted = prevCompletedRef.current;

    // Detect newly completed processes
    const newlyCompleted = completedProcesses.filter((p) => !prevCompleted.has(p.id));

    if (newlyCompleted.length > 0 && completedProcesses.length > 1) {
      // Find the latest completed process
      const latestCompleted = completedProcesses.reduce((latest, p) => {
        const latestEnd = latest.endTime ? new Date(latest.endTime as unknown as string).getTime() : 0;
        const pEnd = p.endTime ? new Date(p.endTime as unknown as string).getTime() : 0;
        return pEnd > latestEnd ? p : latest;
      });

      // Schedule removal of all completed processes except the latest
      completedProcesses.forEach((p) => {
        if (p.id !== latestCompleted.id && !autoRemoveRefs.current.has(p.id) && !completingIds.has(p.id)) {
          scheduleAutoRemove(p.id, 500);
        }
      });
    }

    prevCompletedRef.current = completedIds;
  }, [pipelineProcesses, scheduleAutoRemove, completingIds]);

  // Resume polling after hydration
  useEffect(() => {
    if (!_hasHydrated) return;

    const processes = useAppStore.getState().pipelineProcesses;
    const runningWithBackendId = processes.filter(
      (p) => (p.status === "running" || p.status === "initializing") && p.backendId,
    );

    runningWithBackendId.forEach((process) => {
      if (pollingRefs.current.has(process.id)) return;
      resumePolling(process.id, process.backendId!);
    });

    return () => {
      pollingRefs.current.forEach((timeout) => clearTimeout(timeout));
      pollingRefs.current.clear();
      autoRemoveRefs.current.forEach((timeout) => clearTimeout(timeout));
      autoRemoveRefs.current.clear();
    };
  }, [_hasHydrated, resumePolling]);

  // Watch for newly added processes
  const prevProcessIdsRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    const currentIds = new Set(pipelineProcesses.map((p) => p.id));
    const prevIds = prevProcessIdsRef.current;

    pipelineProcesses.forEach((process) => {
      if (
        !prevIds.has(process.id) &&
        (process.status === "running" || process.status === "initializing") &&
        process.backendId &&
        !pollingRefs.current.has(process.id)
      ) {
        resumePolling(process.id, process.backendId);
      }
    });

    prevProcessIdsRef.current = currentIds;
  }, [pipelineProcesses, resumePolling]);

  // Dismiss handler
  const handleDismiss = useCallback(
    (processId: string) => {
      if (autoRemoveRefs.current.has(processId)) {
        clearTimeout(autoRemoveRefs.current.get(processId));
        autoRemoveRefs.current.delete(processId);
      }
      setFadingIds((prev) => new Set(prev).add(processId));
      setTimeout(() => {
        removeProcess(processId);
        setFadingIds((prev) => {
          const next = new Set(prev);
          next.delete(processId);
          return next;
        });
      }, 300);
    },
    [removeProcess],
  );

  // Nothing to show
  const hasApproval = pendingEntityConfirmation && currentProject;
  const hasContent = pipelineProcesses.length > 0 || hasApproval;
  if (!hasContent) return null;

  const hasCompleted = pipelineProcesses.some(
    (p) => p.status === "complete" || p.status === "error" || p.status === "cancelled",
  );

  return (
    <div className="border-t border-border">
      {/* Section header (expanded sidebar only) */}
      {sidebarOpen && (
        <div className="flex items-center justify-between px-3 pt-3 pb-2">
          <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
            Jobs
          </span>
          {hasCompleted && (
            <button
              onClick={clearCompletedProcesses}
              className="text-xs text-muted-foreground hover:text-foreground transition-colors"
            >
              Clear
            </button>
          )}
        </div>
      )}

      {/* Job list */}
      <div className={cn("space-y-2.5 overflow-y-auto max-h-[480px]", sidebarOpen ? "px-2.5 pb-3" : "px-1.5 py-1.5")}>
        {/* Approval card */}
        {hasApproval && (
          sidebarOpen ? (
            <button
              onClick={() => setEntityConfirmationOpen(true)}
              className="w-full rounded-lg bg-yellow-500/10 px-3 py-2.5 flex items-center gap-2.5 hover:bg-yellow-500/20 transition-colors animate-pulse"
            >
              <Sparkles className="h-4 w-4 text-yellow-400 shrink-0" />
              <span className="text-[13px] font-medium text-yellow-300 truncate">Confirm Entities</span>
            </button>
          ) : (
            <button
              onClick={() => setEntityConfirmationOpen(true)}
              className="flex items-center justify-center py-2 animate-pulse"
              title="Confirm Entities"
            >
              <Sparkles className="h-5 w-5 text-yellow-400" />
            </button>
          )
        )}

        {/* Process items */}
        {pipelineProcesses.map((process) => (
          <JobItem
            key={process.id}
            process={process}
            onDismiss={handleDismiss}
            fadingOut={fadingIds.has(process.id)}
            completing={completingIds.has(process.id)}
            expanded={sidebarOpen}
            highlighted={highlightedProcessId === process.id}
            onHighlightEnd={() => setHighlightedProcessId(null)}
          />
        ))}
      </div>
    </div>
  );
}
