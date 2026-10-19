import { useMemo } from 'react';
import { useLucidboard } from '../../lib/lucidboard-store';
import {
  AlertTriangle, Minus, Plus, Type, Eye, ScanEye,
} from 'lucide-react';

const ISSUE_ICONS: Record<string, typeof AlertTriangle> = {
  remove: Minus,
  alter: AlertTriangle,
  missing: Eye,
  extra: Plus,
  spelling: Type,
};

const ISSUE_COLORS: Record<string, string> = {
  remove: 'text-red-400',
  alter: 'text-amber-400',
  missing: 'text-blue-400',
  extra: 'text-purple-400',
  spelling: 'text-orange-400',
};

function scoreColor(score: number): string {
  if (score >= 8) return 'text-green-400';
  if (score >= 5) return 'text-amber-400';
  return 'text-red-400';
}

function scoreBg(score: number): string {
  if (score >= 8) return 'bg-green-500/10 border-green-500/30';
  if (score >= 5) return 'bg-amber-500/10 border-amber-500/30';
  return 'bg-red-500/10 border-red-500/30';
}

interface ContinuitySummaryTableProps {
  selectedPointId: string;
  onBeatClick: (pointId: string) => void;
}

export function ContinuitySummaryTable({ selectedPointId, onBeatClick }: ContinuitySummaryTableProps) {
  const { getContinuityResult } = useLucidboard();
  const result = getContinuityResult();

  const reports = useMemo(() => result?.reports ?? [], [result]);

  if (reports.length === 0) return null;

  const summary = result?.summary;

  return (
    <div className="border-t border-zinc-800 flex flex-col min-h-0">
      {/* Header */}
      <div className="shrink-0 flex items-center gap-2 px-3 py-2">
        <ScanEye className="h-3 w-3 text-cyan-400" />
        <span className="text-[9px] font-semibold text-zinc-500 uppercase tracking-wider">
          Continuity Edits
        </span>
        {summary && (
          <span className="ml-auto text-[9px] font-mono text-zinc-600">
            avg {summary.avgScore.toFixed(1)}/10
          </span>
        )}
      </div>

      {/* Summary chips */}
      {summary && (
        <div className="shrink-0 flex flex-wrap gap-1 px-3 pb-2">
          {summary.missing > 0 && (
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] bg-blue-500/10 text-blue-400 border border-blue-500/20">
              <Eye className="h-2.5 w-2.5" />{summary.missing}
            </span>
          )}
          {summary.alters > 0 && (
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] bg-amber-500/10 text-amber-400 border border-amber-500/20">
              <AlertTriangle className="h-2.5 w-2.5" />{summary.alters}
            </span>
          )}
          {summary.removes > 0 && (
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] bg-red-500/10 text-red-400 border border-red-500/20">
              <Minus className="h-2.5 w-2.5" />{summary.removes}
            </span>
          )}
          {summary.extra > 0 && (
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] bg-purple-500/10 text-purple-400 border border-purple-500/20">
              <Plus className="h-2.5 w-2.5" />{summary.extra}
            </span>
          )}
          {summary.spelling > 0 && (
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] bg-orange-500/10 text-orange-400 border border-orange-500/20">
              <Type className="h-2.5 w-2.5" />{summary.spelling}
            </span>
          )}
        </div>
      )}

      {/* Beat rows — scrollable */}
      <div className="flex-1 overflow-y-auto min-h-0 px-1">
        <table className="w-full text-[10px]">
          <thead>
            <tr className="text-zinc-600 text-left">
              <th className="px-2 py-1 font-medium">Beat</th>
              <th className="px-1 py-1 font-medium text-center w-10">Score</th>
              <th className="px-1 py-1 font-medium text-center w-10">Match</th>
              <th className="px-1 py-1 font-medium text-center">Issues</th>
            </tr>
          </thead>
          <tbody>
            {reports.map((report) => {
              const isSelected = report.pointId === selectedPointId;
              const issueCounts: Record<string, number> = {};
              for (const issue of report.issues) {
                issueCounts[issue.type] = (issueCounts[issue.type] ?? 0) + 1;
              }

              return (
                <tr
                  key={report.beatShotId}
                  onClick={() => onBeatClick(report.pointId)}
                  className={`cursor-pointer transition-colors border-l-2 ${
                    isSelected
                      ? 'bg-cyan-500/10 border-l-cyan-400'
                      : 'hover:bg-zinc-800/50 border-l-transparent'
                  }`}
                >
                  {/* Beat label + thumbnail */}
                  <td className="px-2 py-1">
                    <div className="flex items-center gap-1.5">
                      {report.imageUrl && (
                        <img
                          src={report.imageUrl}
                          alt=""
                          className="w-6 h-4 rounded-sm object-cover shrink-0"
                        />
                      )}
                      <span className={`truncate ${isSelected ? 'text-cyan-300 font-medium' : 'text-zinc-400'}`}>
                        {report.label.length > 30 ? report.label.slice(-25) : report.label}
                      </span>
                    </div>
                  </td>

                  {/* Score */}
                  <td className="px-1 py-1 text-center">
                    <span className={`font-mono font-bold ${report.score < 0 ? 'text-zinc-600' : scoreColor(report.score)}`}>
                      {report.score < 0 ? '—' : report.score}
                    </span>
                  </td>

                  {/* Match ratio */}
                  <td className="px-1 py-1 text-center">
                    <span className={`font-mono ${scoreColor(report.matchRatio * 10)}`}>
                      {(report.matchRatio * 100).toFixed(0)}%
                    </span>
                  </td>

                  {/* Issue type icons */}
                  <td className="px-1 py-1">
                    <div className="flex items-center justify-center gap-0.5">
                      {report.issues.length === 0 ? (
                        <span className="text-green-500 text-[9px]">✓</span>
                      ) : (
                        Object.entries(issueCounts).map(([type, count]) => {
                          const Icon = ISSUE_ICONS[type] ?? AlertTriangle;
                          return (
                            <span
                              key={type}
                              className={`inline-flex items-center gap-0.5 ${ISSUE_COLORS[type] ?? 'text-zinc-400'}`}
                              title={`${count} ${type}`}
                            >
                              <Icon className="h-2.5 w-2.5" />
                              {count > 1 && <span className="text-[8px]">{count}</span>}
                            </span>
                          );
                        })
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
