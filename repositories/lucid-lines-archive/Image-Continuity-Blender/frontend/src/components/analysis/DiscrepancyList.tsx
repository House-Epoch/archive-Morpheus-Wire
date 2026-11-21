'use client';

import { Discrepancy } from '@/types';
import { getSeverityColor, getEntityTypeIcon } from '@/lib/utils';
import { AlertTriangle, AlertCircle, Info } from 'lucide-react';

interface DiscrepancyListProps {
  discrepancies: Discrepancy[];
}

export function DiscrepancyList({ discrepancies }: DiscrepancyListProps) {
  if (discrepancies.length === 0) {
    return (
      <div className="text-center py-8 text-gray-500">
        <Info className="w-8 h-8 mx-auto mb-2" />
        <p>No discrepancies detected</p>
      </div>
    );
  }

  const getSeverityIcon = (severity: string) => {
    switch (severity) {
      case 'critical':
      case 'high':
        return <AlertTriangle className="w-4 h-4" />;
      case 'medium':
        return <AlertCircle className="w-4 h-4" />;
      default:
        return <Info className="w-4 h-4" />;
    }
  };

  // Sort by severity
  const sortedDiscrepancies = [...discrepancies].sort((a, b) => {
    const order = { critical: 0, high: 1, medium: 2, low: 3 };
    return (order[a.severity] || 4) - (order[b.severity] || 4);
  });

  return (
    <div className="space-y-3">
      {sortedDiscrepancies.map((disc, index) => (
        <div
          key={disc.id || index}
          className="border border-gray-200 rounded-lg p-4 hover:border-gray-300 transition-colors"
        >
          <div className="flex items-start gap-3">
            <div className={`p-2 rounded-lg ${getSeverityColor(disc.severity)}`}>
              {getSeverityIcon(disc.severity)}
            </div>
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 mb-1">
                <span className="text-lg">{getEntityTypeIcon(disc.discrepancy_type)}</span>
                <span className="font-medium text-gray-900">{disc.entity_id}</span>
                <span className={`text-xs px-2 py-0.5 rounded-full ${getSeverityColor(disc.severity)}`}>
                  {disc.severity}
                </span>
              </div>
              <p className="text-sm text-gray-700 mb-2">{disc.description}</p>
              {(disc.expected_value || disc.actual_value) && (
                <div className="text-xs text-gray-500 space-y-1">
                  {disc.expected_value && (
                    <p>Expected: <span className="text-green-600">{disc.expected_value}</span></p>
                  )}
                  {disc.actual_value && (
                    <p>Actual: <span className="text-red-600">{disc.actual_value}</span></p>
                  )}
                </div>
              )}
              <div className="flex items-center gap-4 mt-2 text-xs text-gray-400">
                <span>Source: {disc.source}</span>
                <span>Confidence: {Math.round(disc.confidence * 100)}%</span>
              </div>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

