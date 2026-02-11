"use client";

import { useState, useEffect, useCallback } from "react";
import {
  DollarSign,
  Cpu,
  ImageIcon,
  Hash,
  Loader2,
  AlertTriangle,
} from "lucide-react";
import { cn, fetchAPI } from "@/lib/utils";

type Period = "24h" | "7d" | "30d" | "all";

interface CostSummary {
  total_cost: number;
  llm_cost: number;
  image_cost: number;
  total_llm_calls: number;
  total_tokens: number;
  total_image_generations: number;
}

interface CostByPipeline {
  pipeline_type: string;
  runs: number;
  llm_calls: number;
  image_generations: number;
  cost: number;
}

interface CostByUser {
  email: string;
  llm_calls: number;
  image_generations: number;
  cost: number;
}

const PERIODS: { value: Period; label: string }[] = [
  { value: "24h", label: "24h" },
  { value: "7d", label: "7d" },
  { value: "30d", label: "30d" },
  { value: "all", label: "All" },
];

function CostBar({ value, max }: { value: number; max: number }) {
  const pct = max > 0 ? Math.round((value / max) * 100) : 0;
  return (
    <div className="flex items-center gap-2">
      <div className="flex-1 h-2 bg-[#262626] rounded-full overflow-hidden">
        <div
          className="h-full bg-green-500 rounded-full transition-all duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function CostsTab() {
  const [period, setPeriod] = useState<Period>("30d");
  const [summary, setSummary] = useState<CostSummary | null>(null);
  const [byPipeline, setByPipeline] = useState<CostByPipeline[]>([]);
  const [byUser, setByUser] = useState<CostByUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadCosts = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);

      const [summaryData, pipelineData, userData] = await Promise.all([
        fetchAPI<CostSummary>(`/api/admin/costs/summary?period=${period}`),
        fetchAPI<CostByPipeline[]>(`/api/admin/costs/by-pipeline?period=${period}`),
        fetchAPI<CostByUser[]>(`/api/admin/costs/by-user?period=${period}`),
      ]);

      setSummary(summaryData);
      setByPipeline(pipelineData);
      setByUser(userData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load cost data");
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    loadCosts();
  }, [loadCosts]);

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
          onClick={loadCosts}
          className="mt-4 px-4 py-2 text-sm bg-[#262626] hover:bg-[#333333] rounded-lg transition-colors"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!summary) return null;

  const maxPipelineCost = Math.max(...byPipeline.map((p) => p.cost), 0);
  const maxUserCost = Math.max(...byUser.map((u) => u.cost), 0);

  // Calculate proportions for LLM vs Image cost bar
  const totalCostForBar = summary.llm_cost + summary.image_cost;
  const llmPct =
    totalCostForBar > 0
      ? Math.round((summary.llm_cost / totalCostForBar) * 100)
      : 50;
  const imgPct = 100 - llmPct;

  return (
    <div className="space-y-6">
      {/* Period Selector */}
      <div className="flex items-center gap-2">
        <span className="text-sm text-[#a3a3a3] mr-2">Period:</span>
        {PERIODS.map((p) => (
          <button
            key={p.value}
            onClick={() => setPeriod(p.value)}
            className={cn(
              "px-4 py-1.5 text-sm font-medium rounded-lg border transition-colors",
              period === p.value
                ? "bg-green-500/20 border-green-500/50 text-green-400"
                : "bg-[#1a1a1a] border-[#333333] text-[#a3a3a3] hover:bg-[#262626] hover:text-[#e5e5e5]"
            )}
          >
            {p.label}
          </button>
        ))}
      </div>

      {/* Summary Section */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {/* Total Cost - Large */}
        <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-6 md:col-span-2 lg:col-span-1">
          <div className="flex items-center gap-2 mb-2">
            <DollarSign className="h-5 w-5 text-green-400" />
            <span className="text-sm text-[#a3a3a3]">Total Cost</span>
          </div>
          <div className="text-4xl font-bold text-[#e5e5e5]">
            ${summary.total_cost.toFixed(2)}
          </div>
        </div>

        {/* LLM vs Image Split */}
        <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-6">
          <div className="text-sm text-[#a3a3a3] mb-3">Cost Breakdown</div>
          <div className="space-y-3">
            <div className="flex items-center justify-between text-sm">
              <div className="flex items-center gap-2">
                <Cpu className="h-4 w-4 text-blue-400" />
                <span className="text-[#e5e5e5]">LLM</span>
              </div>
              <span className="font-mono text-[#e5e5e5]">
                ${summary.llm_cost.toFixed(2)}
              </span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <div className="flex items-center gap-2">
                <ImageIcon className="h-4 w-4 text-purple-400" />
                <span className="text-[#e5e5e5]">Image</span>
              </div>
              <span className="font-mono text-[#e5e5e5]">
                ${summary.image_cost.toFixed(2)}
              </span>
            </div>
            {/* Horizontal split bar */}
            <div className="h-3 rounded-full overflow-hidden flex bg-[#262626]">
              <div
                className="bg-blue-500 transition-all duration-300"
                style={{ width: `${llmPct}%` }}
              />
              <div
                className="bg-purple-500 transition-all duration-300"
                style={{ width: `${imgPct}%` }}
              />
            </div>
            <div className="flex justify-between text-xs text-[#a3a3a3]">
              <span>LLM {llmPct}%</span>
              <span>Image {imgPct}%</span>
            </div>
          </div>
        </div>

        {/* Totals */}
        <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg p-6">
          <div className="text-sm text-[#a3a3a3] mb-3">Usage Totals</div>
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm text-[#a3a3a3]">
                <Cpu className="h-4 w-4 text-blue-400" />
                LLM Calls
              </div>
              <span className="text-sm font-bold text-[#e5e5e5]">
                {summary.total_llm_calls.toLocaleString()}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm text-[#a3a3a3]">
                <Hash className="h-4 w-4 text-cyan-400" />
                Total Tokens
              </div>
              <span className="text-sm font-bold text-[#e5e5e5]">
                {summary.total_tokens.toLocaleString()}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm text-[#a3a3a3]">
                <ImageIcon className="h-4 w-4 text-purple-400" />
                Image Gens
              </div>
              <span className="text-sm font-bold text-[#e5e5e5]">
                {summary.total_image_generations.toLocaleString()}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* By Pipeline */}
      <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg">
        <div className="px-5 py-4 border-b border-[#333333]">
          <h3 className="text-sm font-semibold text-[#e5e5e5]">
            Cost by Pipeline Type
          </h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-[#333333]">
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Pipeline Type
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Runs
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  LLM Calls
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Image Gens
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Cost
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3 min-w-[120px]" />
              </tr>
            </thead>
            <tbody>
              {byPipeline.length === 0 ? (
                <tr>
                  <td
                    colSpan={6}
                    className="text-center text-sm text-[#a3a3a3] py-8"
                  >
                    No pipeline cost data
                  </td>
                </tr>
              ) : (
                byPipeline.map((row) => (
                  <tr
                    key={row.pipeline_type}
                    className="border-b border-[#333333] last:border-b-0 hover:bg-[#262626] transition-colors"
                  >
                    <td className="px-5 py-3 text-sm font-medium text-[#e5e5e5] capitalize">
                      {row.pipeline_type.replace(/_/g, " ")}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {row.runs.toLocaleString()}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {row.llm_calls.toLocaleString()}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {row.image_generations.toLocaleString()}
                    </td>
                    <td className="px-5 py-3 text-sm font-mono font-medium text-[#e5e5e5]">
                      ${row.cost.toFixed(2)}
                    </td>
                    <td className="px-5 py-3">
                      <CostBar value={row.cost} max={maxPipelineCost} />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* By User */}
      <div className="bg-[#1a1a1a] border border-[#333333] rounded-lg">
        <div className="px-5 py-4 border-b border-[#333333]">
          <h3 className="text-sm font-semibold text-[#e5e5e5]">
            Cost by User
          </h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-[#333333]">
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Email
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  LLM Calls
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Image Gens
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3">
                  Cost
                </th>
                <th className="text-left text-xs font-medium text-[#a3a3a3] px-5 py-3 min-w-[120px]" />
              </tr>
            </thead>
            <tbody>
              {byUser.length === 0 ? (
                <tr>
                  <td
                    colSpan={5}
                    className="text-center text-sm text-[#a3a3a3] py-8"
                  >
                    No user cost data
                  </td>
                </tr>
              ) : (
                byUser.map((row) => (
                  <tr
                    key={row.email}
                    className="border-b border-[#333333] last:border-b-0 hover:bg-[#262626] transition-colors"
                  >
                    <td className="px-5 py-3 text-sm font-medium text-[#e5e5e5]">
                      {row.email}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {row.llm_calls.toLocaleString()}
                    </td>
                    <td className="px-5 py-3 text-sm text-[#a3a3a3]">
                      {row.image_generations.toLocaleString()}
                    </td>
                    <td className="px-5 py-3 text-sm font-mono font-medium text-[#e5e5e5]">
                      ${row.cost.toFixed(2)}
                    </td>
                    <td className="px-5 py-3">
                      <CostBar value={row.cost} max={maxUserCost} />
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
