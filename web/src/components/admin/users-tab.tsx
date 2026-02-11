"use client";

import { useState, useEffect, useCallback } from "react";
import {
  Search,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  ChevronUp,
  Loader2,
  AlertTriangle,
  Users,
} from "lucide-react";
import { cn, fetchAPI } from "@/lib/utils";

interface UserSummary {
  id: string;
  email: string;
  created_at: string;
  project_count: number;
  pipeline_run_count: number;
  last_sign_in_at: string | null;
}

interface UserDetail {
  id: string;
  email: string;
  created_at: string;
  last_sign_in_at: string | null;
  projects: { id: string; name: string; created_at: string }[];
  cost_summary: {
    total_cost: number;
    llm_calls: number;
    image_generations: number;
  };
}

interface UsersResponse {
  users: UserSummary[];
  total: number;
  page: number;
  per_page: number;
  total_pages: number;
}

function formatDate(dateStr: string | null): string {
  if (!dateStr) return "Never";
  const date = new Date(dateStr);
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function formatDateTime(dateStr: string | null): string {
  if (!dateStr) return "Never";
  const date = new Date(dateStr);
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function UsersTab() {
  const [users, setUsers] = useState<UserSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [expandedUserId, setExpandedUserId] = useState<string | null>(null);
  const [userDetail, setUserDetail] = useState<UserDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadUsers = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const params = new URLSearchParams({
        page: page.toString(),
        per_page: "20",
      });
      if (search.trim()) {
        params.set("search", search.trim());
      }
      const result = await fetchAPI<UsersResponse>(
        `/api/admin/users?${params.toString()}`
      );
      setUsers(result.users);
      setTotalPages(result.total_pages);
      setTotal(result.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users");
    } finally {
      setLoading(false);
    }
  }, [page, search]);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  // Debounced search: reset to page 1 when search changes
  useEffect(() => {
    const timer = setTimeout(() => {
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const loadUserDetail = async (userId: string) => {
    if (expandedUserId === userId) {
      setExpandedUserId(null);
      setUserDetail(null);
      return;
    }
    try {
      setDetailLoading(true);
      setExpandedUserId(userId);
      const result = await fetchAPI<UserDetail>(`/api/admin/users/${userId}`);
      setUserDetail(result);
    } catch {
      setUserDetail(null);
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Search Bar */}
      <div className="flex items-center gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#a3a3a3]" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by email..."
            className="w-full pl-10 pr-4 py-2.5 bg-[#1a1a1a] border border-[#333333] rounded-lg text-sm text-[#e5e5e5] placeholder-[#666666] focus:outline-none focus:border-green-500/50 focus:ring-1 focus:ring-green-500/20 transition-colors"
          />
        </div>
        <span className="text-sm text-[#a3a3a3]">
          {total.toLocaleString()} user{total !== 1 ? "s" : ""}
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
        ) : users.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16">
            <Users className="h-8 w-8 text-[#a3a3a3] mb-3" />
            <p className="text-sm text-[#a3a3a3]">
              {search ? "No users match your search" : "No users found"}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-[#333333]">
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Email
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Joined
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Projects
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Pipeline Runs
                  </th>
                  <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                    Last Sign In
                  </th>
                  <th className="w-10" />
                </tr>
              </thead>
              <tbody>
                {users.map((user) => (
                  <UserRow
                    key={user.id}
                    user={user}
                    isExpanded={expandedUserId === user.id}
                    detail={expandedUserId === user.id ? userDetail : null}
                    detailLoading={expandedUserId === user.id && detailLoading}
                    onToggle={() => loadUserDetail(user.id)}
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

interface UserRowProps {
  user: UserSummary;
  isExpanded: boolean;
  detail: UserDetail | null;
  detailLoading: boolean;
  onToggle: () => void;
}

function UserRow({ user, isExpanded, detail, detailLoading, onToggle }: UserRowProps) {
  return (
    <>
      <tr
        onClick={onToggle}
        className="border-b border-[#333333] last:border-b-0 hover:bg-[#262626] cursor-pointer transition-colors"
      >
        <td className="px-5 py-3 text-sm text-[#e5e5e5] font-medium">
          {user.email}
        </td>
        <td className="px-5 py-3 text-sm text-[#a3a3a3]">
          {formatDate(user.created_at)}
        </td>
        <td className="px-5 py-3 text-sm text-[#a3a3a3]">
          {user.project_count}
        </td>
        <td className="px-5 py-3 text-sm text-[#a3a3a3]">
          {user.pipeline_run_count}
        </td>
        <td className="px-5 py-3 text-sm text-[#a3a3a3]">
          {formatDateTime(user.last_sign_in_at)}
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
          <td colSpan={6} className="px-5 py-4">
            {detailLoading ? (
              <div className="flex items-center justify-center py-6">
                <Loader2 className="h-5 w-5 text-green-500 animate-spin" />
              </div>
            ) : detail ? (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Projects */}
                <div>
                  <h4 className="text-xs font-semibold text-[#a3a3a3] uppercase tracking-wider mb-3">
                    Projects ({detail.projects.length})
                  </h4>
                  {detail.projects.length === 0 ? (
                    <p className="text-sm text-[#666666]">No projects</p>
                  ) : (
                    <div className="space-y-1.5">
                      {detail.projects.map((project) => (
                        <div
                          key={project.id}
                          className="flex items-center justify-between px-3 py-2 bg-[#1a1a1a] rounded-lg border border-[#333333]"
                        >
                          <span className="text-sm text-[#e5e5e5]">
                            {project.name}
                          </span>
                          <span className="text-xs text-[#a3a3a3]">
                            {formatDate(project.created_at)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Cost Summary */}
                <div>
                  <h4 className="text-xs font-semibold text-[#a3a3a3] uppercase tracking-wider mb-3">
                    Cost Summary
                  </h4>
                  <div className="grid grid-cols-3 gap-3">
                    <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-3 text-center">
                      <div className="text-lg font-bold text-[#e5e5e5]">
                        ${detail.cost_summary.total_cost.toFixed(2)}
                      </div>
                      <div className="text-xs text-[#a3a3a3] mt-1">
                        Total Cost
                      </div>
                    </div>
                    <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-3 text-center">
                      <div className="text-lg font-bold text-[#e5e5e5]">
                        {detail.cost_summary.llm_calls.toLocaleString()}
                      </div>
                      <div className="text-xs text-[#a3a3a3] mt-1">
                        LLM Calls
                      </div>
                    </div>
                    <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-3 text-center">
                      <div className="text-lg font-bold text-[#e5e5e5]">
                        {detail.cost_summary.image_generations.toLocaleString()}
                      </div>
                      <div className="text-xs text-[#a3a3a3] mt-1">
                        Image Gens
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-sm text-[#a3a3a3]">
                Failed to load user details
              </p>
            )}
          </td>
        </tr>
      )}
    </>
  );
}
