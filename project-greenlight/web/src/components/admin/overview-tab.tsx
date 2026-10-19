"use client";

import { useState, useEffect } from "react";
import {
  Users,
  FolderGit2,
  Activity,
  Globe,
  DollarSign,
  AlertTriangle,
  Loader2,
} from "lucide-react";
import { cn, fetchAPI } from "@/lib/utils";

interface DashboardData {
  total_users: number;
  total_projects: number;
  active_pipelines: number;
  requests_today: number;
  cost_30d: number;
  errors_today: number;
  recent_pipeline_runs: PipelineRun[];
}

interface PipelineRun {
  id: string;
  pipeline_type: string;
  project_name: string;
  status: string;
  started_at: string;
  completed_at: string | null;
}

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

interface StatCardProps {
  title: string;
  value: string | number;
  icon: React.ReactNode;
  accent?: string;
  pulse?: boolean;
}

function StatCard({ title, value, icon, accent, pulse }: StatCardProps) {
  return (
    <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-5">
      <div className="flex items-center justify-between mb-3">
        <span className="text-sm text-[#a3a3a3]">{title}</span>
        <div className={cn("p-2 rounded-lg bg-[#262626]", accent)}>
          {icon}
        </div>
      </div>
      <div className="flex items-center gap-2">
        <span className="text-2xl font-bold text-[#e5e5e5]">{value}</span>
        {pulse && (
          <span className="h-2.5 w-2.5 rounded-full bg-green-500 animate-pulse" />
        )}
      </div>
    </div>
  );
}

export function OverviewTab() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadDashboard();
  }, []);

  const loadDashboard = async () => {
    try {
      setLoading(true);
      setError(null);
      const result = await fetchAPI<DashboardData>("/api/admin/dashboard");
      setData(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="h-8 w-8 text-green-500 animate-spin" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex flex-col items-center justify-center py-20">
        <AlertTriangle className="h-8 w-8 text-red-400 mb-3" />
        <p className="text-red-400 text-sm">{error}</p>
        <button
          onClick={loadDashboard}
          className="mt-4 px-4 py-2 text-sm bg-[#262626] hover:bg-[#333333] rounded-lg transition-colors"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!data) return null;

  return (
    <div className="space-y-6">
      {/* Stat Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        <StatCard
          title="Total Users"
          value={data.total_users.toLocaleString()}
          icon={<Users className="h-5 w-5 text-blue-400" />}
        />
        <StatCard
          title="Total Projects"
          value={data.total_projects.toLocaleString()}
          icon={<FolderGit2 className="h-5 w-5 text-purple-400" />}
        />
        <StatCard
          title="Active Pipelines"
          value={data.active_pipelines}
          icon={<Activity className="h-5 w-5 text-green-400" />}
          pulse={data.active_pipelines > 0}
        />
        <StatCard
          title="Requests Today"
          value={data.requests_today.toLocaleString()}
          icon={<Globe className="h-5 w-5 text-cyan-400" />}
        />
        <StatCard
          title="Cost (30d)"
          value={`$${data.cost_30d.toFixed(2)}`}
          icon={<DollarSign className="h-5 w-5 text-amber-400" />}
        />
        <StatCard
          title="Errors Today"
          value={data.errors_today}
          icon={
            <AlertTriangle
              className={cn(
                "h-5 w-5",
                data.errors_today > 0 ? "text-red-400" : "text-[#a3a3a3]"
              )}
            />
          }
          accent={data.errors_today > 0 ? "bg-red-500/10" : undefined}
        />
      </div>

      {/* Recent Pipeline Runs */}
      <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg">
        <div className="px-5 py-4 border-b border-[#333333]">
          <h3 className="text-sm font-semibold text-[#e5e5e5]">
            Recent Pipeline Runs
          </h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-[#333333]">
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Type
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Project
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Status
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Started
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Duration
                </th>
              </tr>
            </thead>
            <tbody>
              {data.recent_pipeline_runs.length === 0 ? (
                <tr>
                  <td
                    colSpan={5}
                    className="text-center text-sm text-[#a3a3a3] py-8"
                  >
                    No pipeline runs yet
                  </td>
                </tr>
              ) : (
                data.recent_pipeline_runs.map((run) => (
                  <tr
                    key={run.id}
                    className="border-b border-[#333333] last:border-b-0 hover:bg-[#262626] transition-colors"
                  >
                    <td className="px-5 py-3 text-sm font-medium text-[#e5e5e5] capitalize">
                      {run.pipeline_type.replace(/_/g, " ")}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {run.project_name}
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge status={run.status} />
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {formatRelativeTime(run.started_at)}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3] font-mono">
                      {formatDuration(run.started_at, run.completed_at)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
