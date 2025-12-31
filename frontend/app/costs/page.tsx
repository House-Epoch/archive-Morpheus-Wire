'use client';

import { useState, useEffect } from 'react';
import { api } from '@/lib/api';

type Period = 'day' | 'week' | 'month' | 'all';

interface CostSummary {
  period: string;
  summary: {
    total_cost: number;
    total_input_tokens: number;
    total_output_tokens: number;
    call_count: number;
    by_type: Record<string, { cost: number; count: number }>;
    by_model: Record<string, { cost: number; count: number }>;
  };
}

export default function CostsPage() {
  const [period, setPeriod] = useState<Period>('month');
  const [data, setData] = useState<CostSummary | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadCosts();
  }, [period]);

  const loadCosts = async () => {
    setIsLoading(true);
    try {
      const result = await api.getCosts(period);
      setData(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load costs');
    } finally {
      setIsLoading(false);
    }
  };

  const formatCost = (cost: number) => {
    if (cost < 0.01) {
      return `$${cost.toFixed(6)}`;
    }
    return `$${cost.toFixed(4)}`;
  };

  const formatTokens = (tokens: number) => {
    if (tokens >= 1000000) {
      return `${(tokens / 1000000).toFixed(2)}M`;
    }
    if (tokens >= 1000) {
      return `${(tokens / 1000).toFixed(1)}k`;
    }
    return tokens.toString();
  };

  return (
    <div className="container mx-auto px-4 py-8">
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Cost Dashboard</h1>
        <div className="flex gap-2">
          {(['day', 'week', 'month', 'all'] as Period[]).map((p) => (
            <button
              key={p}
              onClick={() => setPeriod(p)}
              className={`px-4 py-2 rounded-lg text-sm transition-colors ${
                period === p
                  ? 'bg-primary-500 text-white'
                  : 'bg-gray-700 text-gray-400 hover:text-white'
              }`}
            >
              {p.charAt(0).toUpperCase() + p.slice(1)}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="p-4 bg-red-900/50 border border-red-700 rounded-lg text-red-200 mb-6">
          {error}
        </div>
      )}

      {isLoading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin w-8 h-8 border-4 border-primary-500 border-t-transparent rounded-full"></div>
        </div>
      ) : data?.summary ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
          {/* Total Cost */}
          <div className="bg-gray-800 rounded-lg p-6 border border-gray-700">
            <h3 className="text-sm text-gray-400 mb-2">Total Cost</h3>
            <div className="text-3xl font-bold text-green-400">
              {formatCost(data.summary.total_cost || 0)}
            </div>
          </div>

          {/* Total Tokens */}
          <div className="bg-gray-800 rounded-lg p-6 border border-gray-700">
            <h3 className="text-sm text-gray-400 mb-2">Total Tokens</h3>
            <div className="text-3xl font-bold text-primary-400">
              {formatTokens((data.summary.total_input_tokens || 0) + (data.summary.total_output_tokens || 0))}
            </div>
            <div className="text-xs text-gray-500 mt-1">
              {formatTokens(data.summary.total_input_tokens || 0)} in / {formatTokens(data.summary.total_output_tokens || 0)} out
            </div>
          </div>

          {/* API Calls */}
          <div className="bg-gray-800 rounded-lg p-6 border border-gray-700">
            <h3 className="text-sm text-gray-400 mb-2">API Calls</h3>
            <div className="text-3xl font-bold text-accent-400">
              {data.summary.call_count || 0}
            </div>
          </div>

          {/* Avg Cost per Call */}
          <div className="bg-gray-800 rounded-lg p-6 border border-gray-700">
            <h3 className="text-sm text-gray-400 mb-2">Avg Cost/Call</h3>
            <div className="text-3xl font-bold text-yellow-400">
              {formatCost((data.summary.total_cost || 0) / Math.max(data.summary.call_count || 1, 1))}
            </div>
          </div>
        </div>
      ) : (
        <div className="text-center py-12 text-gray-500">
          No cost data available for this period.
        </div>
      )}
    </div>
  );
}

