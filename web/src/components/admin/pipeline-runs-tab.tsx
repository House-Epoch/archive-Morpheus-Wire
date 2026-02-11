"use client";

import { useState, useEffect, useCallback } from "react";
import {
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  ChevronUp,
  Loader2,
  AlertTriangle,
  Workflow,
  Filter,
} from "lucide-react";
import { cn, fetchAPI } from "@/lib/utils";

interface PipelineRun {
  id: string;
  pipeline_type: string;
  user_email: string;
  project_name: string;
  status: string;
  progress: number;
  started_at: string;
  completed_at: string | null;
}

interface PipelineRunDetail {
  id: string;
  pipeline_type: string;
  status: string;
  progress: number;
  started_at: string;
  completed_at: string | null;
  stages: { name: string; status: string; message?: string }[];
  logs: string[];
}

interface PipelineRunsResponse {
  runs: PipelineRun[];
  total: number;
  page: number;
  per_page: number;
  total_pages: number;
}

const STATUS_OPTIONS = ["All", "running", "complete", "error", "initializing"];
const PIPELINE_TYPE_OPTIONS = [
  "All",
  "writer",
  "director",
  "storyboard",
  "references",
  "outline_generator",
  "world_builder",
];

function formatDuration(startedAt: string, completedAt: string | null): string {
  const start = new Date(startedAt).getTime();
  const end = completedAt ? new Date(completedAt).getTime() : Date.now();
  const seconds = Math.floor((end - start) / 1000);
  if (seconds < 60) return `${seconds}s`;
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  if (mins < 60) return `${mins}m ${secs}s`;
  const hours = Math.floor(mins / 60);
  const remainMins = mins % 60;
  return `${hours}h ${remainMins}m`;
}

function formatRelativeTime(dateStr: string): string {
  const date = new Date(dateStr);
  const now = Date.now();
  const diff = now - date.getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    running: "bg-blue-500/20 text-blue-400",
    complete: "bg-green-500/20 text-green-400",
    error: "bg-red-500/20 text-red-400",
    initializing: "bg-yellow-500/20 text-yellow-400",
  };

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full font-medium",
        styles[status] || "bg-[#262626] text-[#a3a3a3]"
      )}
    >
      {status === "running" && (
        <span className="h-1.5 w-1.5 rounded-full bg-blue-400 animate-pulse" />
      )}
      {status}
    </span>
  );
}

function StageBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    running: "text-blue-400",
    complete: "text-green-400",
    error: "text-red-400",
    pending: "text-[#a3a3a3]",
    initializing: "text-yellow-400",
  };

  const icons: Record<string, string> = {
    running: "animate-spin",
    complete: "",
    error: "",
    pending: "",
    initializing: "animate-spin",
  };

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-xs font-medium",
        styles[status] || "text-[#a3a3a3]"
      )}
    >
      {(status === "running" || status === "initializing") && (
        <Loader2 className={cn("h-3 w-3", icons[status])} />
      )}
      {status}
    </span>
  );
}

function ProgressBar({ progress }: { progress: number }) {
  const pct = Math.round(progress * 100);
  return (
    <div className="flex items-center gap-2">
      <div className="flex-1 h-1.5 bg-[#262626] rounded-full overflow-hidden">
        <div
          className={cn(
            "h-full rounded-full transition-all duration-300",
            pct === 100 ? "bg-green-500" : "bg-blue-500"
          )}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="text-xs text-[#a3a3a3] w-9 text-right font-mono">
        {pct}%
      </span>
    </div>
  );
}

export function PipelineRunsTab() {
  const [runs, setRuns] = useState<PipelineRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [statusFilter, setStatusFilter] = useState("All");
  const [typeFilter, setTypeFilter] = useState("All");
  const [expandedRunId, setExpandedRunId] = useState<string | null>(null);
  const [runDetail, setRunDetail] = useState<PipelineRunDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadRuns = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const params = new URLSearchParams({
        page: page.toString(),
        per_page: "50",
      });
      if (statusFilter !== "All") params.set("status", statusFilter);
      if (typeFilter !== "All") params.set("pipeline_type", typeFilter);

      const result = await fetchAPI<PipelineRunsResponse>(
        `/api/admin/pipeline-runs?${params.toString()}`
      );
      setRuns(result.runs);
      setTotalPages(result.total_pages);
      setTotal(result.total);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load pipeline runs"
      );
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter, typeFilter]);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  // Reset to page 1 when filters change
  useEffect(() => {
    setPage(1);
  }, [statusFilter, typeFilter]);

  const loadRunDetail = async (runId: string) => {
    if (expandedRunId === runId) {
      setExpandedRunId(null);
      setRunDetail(null);
      return;
    }
    try {
      setDetailLoading(true);
      setExpandedRunId(runId);
      const result = await fetchAPI<PipelineRunDetail>(
        `/api/admin/pipeline-runs/${runId}`
      );
      setRunDetail(result);
    } catch {
      setRunDetail(null);
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Filter Bar */}
      <div className="flex items-center gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          <Filter className="h-4 w-4 text-[#a3a3a3]" />
          <span className="text-sm text-[#a3a3a3]">Filters:</span>
        </div>

        {/* Status Filter */}
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="bg-[#1a1a1a] border border-[#333333] rounded-lg px-3 py-2 text-sm text-[#e5e5e5] focus:outline-none focus:border-green-500/50 cursor-pointer"
        >
          {STATUS_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              {opt === "All" ? "All Statuses" : opt}
            </option>
          ))}
        </select>

        {/* Pipeline Type Filter */}
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="bg-[#1a1a1a] border border-[#333333] rounded-lg px-3 py-2 text-sm text-[#e5e5e5] focus:outline-none focus:border-green-500/50 cursor-pointer"
        >
          {PIPELINE_TYPE_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              {opt === "All" ? "All Types" : opt.replace(/_/g, " ")}
            </option>
          ))}
        </select>

        <span className="text-sm text-[#a3a3a3] ml-auto">
          {total.toLocaleString()} run{total !== 1 ? "s" : ""}
        </span>
      </div>

      {/* Table */}
      <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg overflow-hidden">
        {loading ? (
          <div className="flex items-center justify-center py-16">
            <Loader2 className="h-6 w-6 text-green-500 animate-spin" />
          </div>
        ) : error ? (
          <div className="flex flex-col items-center justify-center py-16">
            <AlertTriangle className="h-6 w-6 text-red-400 mb-2" />
            <p className="text-red-400 text-sm">{error}</p>
          </div>
        ) : runs.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16">
            <Workflow className="h-8 w-8 text-[#a3a3a3] mb-3" />
            <p className="text-sm text-[#a3a3a3]">No pipeline runs found</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-[#333333]">
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Type
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    User
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Project
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Status
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3 min-w-[140px]">
                    Progress
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Started
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Duration
                  </th>
                  <th className="w-10" />
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => (
                  <RunRow
                    key={run.id}
                    run={run}
                    isExpanded={expandedRunId === run.id}
                    detail={expandedRunId === run.id ? runDetail : null}
                    detailLoading={expandedRunId === run.id && detailLoading}
                    onToggle={() => loadRunDetail(run.id)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between">
          <span className="text-sm text-[#a3a3a3]">
            Page {page} of {totalPages}
          </span>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={page <= 1}
              className={cn(
                "flex items-center gap-1 px-3 py-1.5 text-sm rounded-lg border border-[#333333] transition-colors",
                page <= 1
                  ? "text-[#555555] cursor-not-allowed"
                  : "text-[#a3a3a3] hover:bg-[#262626] hover:text-[#e5e5e5]"
              )}
            >
              <ChevronLeft className="h-4 w-4" />
              Prev
            </button>
            <button
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              disabled={page >= totalPages}
              className={cn(
                "flex items-center gap-1 px-3 py-1.5 text-sm rounded-lg border border-[#333333] transition-colors",
                page >= totalPages
                  ? "text-[#555555] cursor-not-allowed"
                  : "text-[#a3a3a3] hover:bg-[#262626] hover:text-[#e5e5e5]"
              )}
            >
              Next
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

interface RunRowProps {
  run: PipelineRun;
  isExpanded: boolean;
  detail: PipelineRunDetail | null;
  detailLoading: boolean;
  onToggle: () => void;
}

function RunRow({ run, isExpanded, detail, detailLoading, onToggle }: RunRowProps) {
  return (
    <>
      <tr
        onClick={onToggle}
        className="border-b border-[#333333] last:border-b-0 hover:bg-[#262626] cursor-pointer transition-colors"
      >
        <td className="px-5 py-3 text-sm font-medium text-[#e5e5e5] capitalize">
          {run.pipeline_type.replace(/_/g, " ")}
        </td>
        <td className="px-5 py-3 text-sm text-[#a3a3a3]">
          {run.user_email}
        </td>
        <td className="px-5 py-3 text-sm text-[#a3a3a3]">
          {run.project_name}
        </td>
        <td className="px-5 py-3">
          <StatusBadge status={run.status} />
        </td>
        <td className="px-5 py-3">
          <ProgressBar progress={run.progress} />
        </td>
        <td className="px-5 py-3 text-sm text-[#a3a3a3]">
          {formatRelativeTime(run.started_at)}
        </td>
        <td className="px-5 py-3 text-sm text-[#a3a3a3] font-mono">
          {formatDuration(run.started_at, run.completed_at)}
        </td>
        <td className="px-3 py-3">
          {isExpanded ? (
            <ChevronUp className="h-4 w-4 text-[#a3a3a3]" />
          ) : (
            <ChevronDown className="h-4 w-4 text-[#a3a3a3]" />
          )}
        </td>
      </tr>
      {isExpanded && (
        <tr className="bg-[#0f0f0f]">
          <td colSpan={8} className="px-5 py-4">
            {detailLoading ? (
              <div className="flex items-center justify-center py-6">
                <Loader2 className="h-5 w-5 text-green-500 animate-spin" />
              </div>
            ) : detail ? (
              <div className="space-y-4">
                {/* Stages */}
                {detail.stages.length > 0 && (
                  <div>
                    <h4 className="text-xs font-semibold text-[#a3a3a3] uppercase tracking-wider mb-2">
                      Stages
                    </h4>
                    <div className="space-y-1">
                      {detail.stages.map((stage, idx) => (
                        <div
                          key={idx}
                          className="flex items-center gap-3 px-3 py-2 bg-[#1a1a1a] rounded border border-[#333333]"
                        >
                          <StageBadge status={stage.status} />
                          <span className="text-sm text-[#e5e5e5] font-medium">
                            {stage.name}
                          </span>
                          {stage.message && (
                            <span className="text-xs text-[#a3a3a3] ml-auto">
                              {stage.message}
                            </span>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Logs */}
                <div>
                  <h4 className="text-xs font-semibold text-[#a3a3a3] uppercase tracking-wider mb-2">
                    Logs
                  </h4>
                  <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-4 max-h-[300px] overflow-y-auto">
                    {detail.logs.length === 0 ? (
                      <p className="text-xs text-[#666666] font-mono">
                        No logs available
                      </p>
                    ) : (
                      <div className="space-y-0.5 font-mono text-xs text-[#a3a3a3]">
                        {detail.logs.map((log, idx) => (
                          <div
                            key={idx}
                            className={cn(
                              "py-0.5",
                              log.toLowerCase().includes("error") &&
                                "text-red-400",
                              log.toLowerCase().includes("complete") &&
                                "text-green-400",
                              log.toLowerCase().includes("warning") &&
                                "text-yellow-400"
                            )}
                          >
                            {log}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-sm text-[#a3a3a3]">
                Failed to load run details
              </p>
            )}
          </td>
        </tr>
      )}
    </>
  );
}
