"use client";

import { useState, useEffect, useCallback } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Search,
  Loader2,
  AlertTriangle,
  Globe,
  Filter,
} from "lucide-react";
import { cn, fetchAPI } from "@/lib/utils";

interface RequestLog {
  id: string;
  timestamp: string;
  method: string;
  path: string;
  status_code: number;
  duration_ms: number;
  user_email: string | null;
}

interface RequestLogsResponse {
  logs: RequestLog[];
  total: number;
  page: number;
  per_page: number;
  total_pages: number;
}

const METHOD_OPTIONS = ["All", "GET", "POST", "PUT", "DELETE", "PATCH"];
const STATUS_OPTIONS = ["All", "2xx", "4xx", "5xx"];

function formatTime(dateStr: string): string {
  const date = new Date(dateStr);
  return date.toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function MethodBadge({ method }: { method: string }) {
  const styles: Record<string, string> = {
    GET: "bg-blue-500/20 text-blue-400",
    POST: "bg-green-500/20 text-green-400",
    PUT: "bg-amber-500/20 text-amber-400",
    DELETE: "bg-red-500/20 text-red-400",
    PATCH: "bg-purple-500/20 text-purple-400",
  };

  return (
    <span
      className={cn(
        "inline-flex items-center text-xs px-2 py-0.5 rounded font-mono font-medium",
        styles[method] || "bg-[#262626] text-[#a3a3a3]"
      )}
    >
      {method}
    </span>
  );
}

function StatusCode({ code }: { code: number }) {
  const color =
    code >= 500
      ? "text-red-400"
      : code >= 400
        ? "text-yellow-400"
        : code >= 300
          ? "text-blue-400"
          : "text-green-400";

  return (
    <span className={cn("text-sm font-mono font-medium", color)}>{code}</span>
  );
}

export function RequestLogsTab() {
  const [logs, setLogs] = useState<RequestLog[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [methodFilter, setMethodFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [pathSearch, setPathSearch] = useState("");

  const loadLogs = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const params = new URLSearchParams({
        page: page.toString(),
        per_page: "100",
      });
      if (methodFilter !== "All") params.set("method", methodFilter);
      if (statusFilter !== "All") params.set("status_code", statusFilter);
      if (pathSearch.trim()) params.set("path", pathSearch.trim());

      const result = await fetchAPI<RequestLogsResponse>(
        `/api/admin/request-logs?${params.toString()}`
      );
      setLogs(result.logs);
      setTotalPages(result.total_pages);
      setTotal(result.total);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load request logs"
      );
    } finally {
      setLoading(false);
    }
  }, [page, methodFilter, statusFilter, pathSearch]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  // Reset page when filters change
  useEffect(() => {
    setPage(1);
  }, [methodFilter, statusFilter]);

  // Debounced path search
  useEffect(() => {
    const timer = setTimeout(() => {
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [pathSearch]);

  return (
    <div className="space-y-4">
      {/* Filter Bar */}
      <div className="flex items-center gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          <Filter className="h-4 w-4 text-[#a3a3a3]" />
          <span className="text-sm text-[#a3a3a3]">Filters:</span>
        </div>

        {/* Method Filter */}
        <select
          value={methodFilter}
          onChange={(e) => setMethodFilter(e.target.value)}
          className="bg-[#1a1a1a] border border-[#333333] rounded-lg px-3 py-2 text-sm text-[#e5e5e5] focus:outline-none focus:border-green-500/50 cursor-pointer"
        >
          {METHOD_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              {opt === "All" ? "All Methods" : opt}
            </option>
          ))}
        </select>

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

        {/* Path Search */}
        <div className="relative flex-1 max-w-xs">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#a3a3a3]" />
          <input
            type="text"
            value={pathSearch}
            onChange={(e) => setPathSearch(e.target.value)}
            placeholder="Filter by path..."
            className="w-full pl-10 pr-4 py-2 bg-[#1a1a1a] border border-[#333333] rounded-lg text-sm text-[#e5e5e5] placeholder-[#666666] focus:outline-none focus:border-green-500/50 focus:ring-1 focus:ring-green-500/20 transition-colors"
          />
        </div>

        <span className="text-sm text-[#a3a3a3] ml-auto">
          {total.toLocaleString()} request{total !== 1 ? "s" : ""}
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
        ) : logs.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16">
            <Globe className="h-8 w-8 text-[#a3a3a3] mb-3" />
            <p className="text-sm text-[#a3a3a3]">No request logs found</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-[#333333]">
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Time
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Method
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Path
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Status
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Duration
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    User
                  </th>
                </tr>
              </thead>
              <tbody>
                {logs.map((log) => (
                  <tr
                    key={log.id}
                    className="border-b border-[#333333] last:border-b-0 hover:bg-[#262626] transition-colors"
                  >
                    <td className="px-5 py-2.5 text-sm text-[#a3a3a3] font-mono">
                      {formatTime(log.timestamp)}
                    </td>
                    <td className="px-5 py-2.5">
                      <MethodBadge method={log.method} />
                    </td>
                    <td className="px-5 py-2.5 text-sm text-[#e5e5e5] font-mono max-w-[300px] truncate">
                      {log.path}
                    </td>
                    <td className="px-5 py-2.5">
                      <StatusCode code={log.status_code} />
                    </td>
                    <td className="px-5 py-2.5 text-sm text-[#a3a3a3] font-mono">
                      {log.duration_ms}ms
                    </td>
                    <td className="px-5 py-2.5 text-sm text-[#a3a3a3]">
                      {log.user_email || (
                        <span className="text-[#666666]">anonymous</span>
                      )}
                    </td>
                  </tr>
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
