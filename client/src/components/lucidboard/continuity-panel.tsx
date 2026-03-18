import { useState, useCallback } from 'react';
import {
  useLucidboard, beatShotRequest,
  type ContinuityIssue, type ContinuitySweepResult,
} from '../../lib/lucidboard-store';
import {
  ScanEye, X, AlertTriangle, Minus, Plus, Type, Eye, Sparkles,
  ChevronDown, ChevronRight, Loader2,
} from 'lucide-react';

// ── Issue type styling ──

const ISSUE_STYLES: Record<string, { icon: typeof AlertTriangle; color: string; bg: string; label: string }> = {
  remove:   { icon: Minus,          color: 'text-red-400',    bg: 'bg-red-500/15',    label: 'Remove' },
  alter:    { icon: AlertTriangle,  color: 'text-amber-400',  bg: 'bg-amber-500/15',  label: 'Alter' },
  missing:  { icon: Eye,            color: 'text-blue-400',   bg: 'bg-blue-500/15',   label: 'Missing' },
  extra:    { icon: Plus,           color: 'text-purple-400', bg: 'bg-purple-500/15',  label: 'Extra' },
  spelling: { icon: Type,           color: 'text-orange-400', bg: 'bg-orange-500/15',  label: 'Spelling' },
};

const SEVERITY_DOTS: Record<string, string> = {
  high: 'bg-red-500',
  medium: 'bg-amber-500',
  low: 'bg-zinc-500',
};

interface ContinuityPanelProps {
  sourceId: string;
  onClose: () => void;
}

export function ContinuityPanel({ sourceId, onClose }: ContinuityPanelProps) {
  const { setLucidboardSelectedId, lucidboardCards, lucidboardSelectedIds, getContinuityResult, setContinuityResult } = useLucidboard();
  const [result, setResult] = useState<ContinuitySweepResult | null>(getContinuityResult());
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedBeats, setExpandedBeats] = useState<Set<string>>(new Set());
  const [filterType, setFilterType] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);

  // Get selected cards that have images (candidates for analysis)
  const selectedWithImages = lucidboardCards.filter(
    c => lucidboardSelectedIds.includes(c.id) && c.imageUrl
  );
  const allWithImages = lucidboardCards.filter(c => c.imageUrl);
  // If only 1 selected (default single selection), analyze all with images
  const cardsToAnalyze = selectedWithImages.length > 1 ? selectedWithImages : allWithImages;

  const runSweep = useCallback(async () => {
    setLoading(true);
    setError(null);
    setProgress({ done: 0, total: cardsToAnalyze.length });

    try {
      // Send pointIds of selected cards to restrict the sweep
      const pointIds = cardsToAnalyze.map(c => c.pointId);
      const data = await beatShotRequest<ContinuitySweepResult>(
        `/sources/${sourceId}/continuity-sweep`,
        { method: 'POST', body: JSON.stringify({ pointIds, limit: 3 }) },
      );
      setResult(data);
      setContinuityResult(data);
      setProgress(null);
      // Auto-expand beats with issues
      const withIssues = new Set(
        data.reports.filter(r => r.issues.length > 0).map(r => r.beatShotId)
      );
      setExpandedBeats(withIssues);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sweep failed');
      setProgress(null);
    } finally {
      setLoading(false);
    }
  }, [sourceId, cardsToAnalyze]);

  const toggleBeat = (id: string) => {
    setExpandedBeats(prev => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  const jumpToBeat = (pointId: string) => {
    const card = lucidboardCards.find(c => c.pointId === pointId);
    if (card) setLucidboardSelectedId(card.id);
  };

  const filteredReports = result?.reports.filter(r => {
    if (!filterType) return r.issues.length > 0;
    return r.issues.some(i => i.type === filterType);
  }) ?? [];

  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center">
      <div className="bg-zinc-900 border border-zinc-700 rounded-xl w-full max-w-3xl max-h-[80vh] flex flex-col shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-3 border-b border-zinc-800">
          <div className="flex items-center gap-2">
            <ScanEye className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-white">Continuity Sweep</h2>
            {result && (
              <span className="text-[10px] text-zinc-500 font-mono">
                Isaac 0.1 · {result.analyzedFrames}/{result.totalFrames} frames
              </span>
            )}
          </div>
          <button onClick={onClose} className="text-zinc-500 hover:text-white transition-colors">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto">
          {/* Not yet run */}
          {!result && !loading && !error && (
            <div className="flex flex-col items-center justify-center py-16 gap-4">
              <ScanEye className="h-10 w-10 text-zinc-600" />
              <p className="text-sm text-zinc-400 text-center max-w-xs">
                {selectedWithImages.length > 1
                  ? `Analyze ${selectedWithImages.length} selected frames for continuity issues.`
                  : `Analyze all ${allWithImages.length} generated frames for continuity issues — missing entities, wrong costumes, spelling errors, and more.`}
              </p>
              <button
                onClick={runSweep}
                disabled={cardsToAnalyze.length === 0}
                className="inline-flex items-center gap-2 px-4 py-2 bg-cyan-500 text-black rounded-lg text-sm font-medium hover:bg-cyan-400 transition-colors disabled:opacity-50"
              >
                <Sparkles className="h-4 w-4" />
                {selectedWithImages.length > 1
                  ? `Sweep Selected (${selectedWithImages.length})`
                  : 'Run Continuity Sweep'}
              </button>
            </div>
          )}

          {/* Loading */}
          {loading && (
            <div className="flex flex-col items-center justify-center py-16 gap-3">
              <Loader2 className="h-6 w-6 text-cyan-400 animate-spin" />
              <p className="text-sm text-zinc-400">Analyzing frames with Isaac 0.1…</p>
              {progress && (
                <p className="text-[10px] text-zinc-600">
                  {progress.total} frame{progress.total !== 1 ? 's' : ''} queued
                </p>
              )}
              <p className="text-[10px] text-zinc-600">This may take a minute per frame</p>
            </div>
          )}

          {/* Error */}
          {error && (
            <div className="p-6 text-center">
              <p className="text-sm text-red-400 mb-3">{error}</p>
              <button
                onClick={runSweep}
                className="text-xs text-zinc-400 hover:text-white underline"
              >
                Retry
              </button>
            </div>
          )}

          {/* Results */}
          {result && !loading && (
            <>
              {/* Summary bar */}
              <div className="px-5 py-3 border-b border-zinc-800 flex items-center gap-4 flex-wrap">
                <div className="flex items-center gap-1.5 text-xs text-zinc-400">
                  Score:
                  <span className={`font-mono font-bold ${
                    result.summary.avgScore >= 8 ? 'text-green-400' :
                    result.summary.avgScore >= 5 ? 'text-amber-400' : 'text-red-400'
                  }`}>
                    {result.summary.avgScore}/10
                  </span>
                </div>
                <div className="flex items-center gap-1.5 text-xs text-zinc-400">
                  Match:
                  <span className={`font-mono font-bold ${
                    result.summary.avgMatchRatio >= 0.7 ? 'text-green-400' :
                    result.summary.avgMatchRatio >= 0.4 ? 'text-amber-400' : 'text-red-400'
                  }`}>
                    {(result.summary.avgMatchRatio * 100).toFixed(0)}%
                  </span>
                </div>

                {/* Filter pills */}
                {(['remove', 'alter', 'missing', 'extra', 'spelling'] as const).map(type => {
                  const count = result.summary[type === 'remove' ? 'removes' : type === 'alter' ? 'alters' : type];
                  if (count === 0) return null;
                  const style = ISSUE_STYLES[type];
                  return (
                    <button
                      key={type}
                      onClick={() => setFilterType(filterType === type ? null : type)}
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium transition-colors ${
                        filterType === type ? `${style.bg} ${style.color} ring-1 ring-current` : `${style.bg} ${style.color} opacity-70 hover:opacity-100`
                      }`}
                    >
                      <style.icon className="h-2.5 w-2.5" />
                      {style.label}: {count}
                    </button>
                  );
                })}

                <button
                  onClick={runSweep}
                  className="ml-auto text-[10px] text-zinc-500 hover:text-cyan-400 transition-colors"
                >
                  Re-run
                </button>
              </div>

              {/* Beat reports */}
              <div className="divide-y divide-zinc-800/50">
                {filteredReports.length === 0 && (
                  <div className="py-10 text-center text-sm text-zinc-500">
                    {result.issues.length === 0
                      ? 'No continuity issues detected — all frames pass.'
                      : 'No issues match the current filter.'}
                  </div>
                )}

                {filteredReports.map(report => {
                  const expanded = expandedBeats.has(report.beatShotId);
                  const issues = filterType
                    ? report.issues.filter(i => i.type === filterType)
                    : report.issues;

                  return (
                    <div key={report.beatShotId} className="group">
                      {/* Beat header row */}
                      <button
                        onClick={() => toggleBeat(report.beatShotId)}
                        className="w-full flex items-center gap-3 px-5 py-2.5 hover:bg-zinc-800/40 transition-colors text-left"
                      >
                        {expanded
                          ? <ChevronDown className="h-3 w-3 text-zinc-500 shrink-0" />
                          : <ChevronRight className="h-3 w-3 text-zinc-500 shrink-0" />
                        }

                        {/* Thumbnail */}
                        {report.imageUrl && (
                          <img
                            src={report.imageUrl}
                            alt=""
                            className="w-10 h-7 object-cover rounded border border-zinc-700 shrink-0"
                          />
                        )}

                        <div className="flex-1 min-w-0">
                          <span className="text-xs font-medium text-zinc-200 truncate block">
                            {report.label}
                          </span>
                          {report.breadcrumb && (
                            <span className="text-[10px] text-zinc-600 font-mono truncate block">
                              {report.breadcrumb}
                            </span>
                          )}
                        </div>

                        {/* Issue count chips */}
                        <div className="flex items-center gap-1.5 shrink-0">
                          {issues.map((issue, idx) => {
                            const style = ISSUE_STYLES[issue.type];
                            return (
                              <span
                                key={idx}
                                className={`w-2 h-2 rounded-full ${SEVERITY_DOTS[issue.severity]}`}
                                title={`${issue.type} (${issue.severity}): ${issue.description}`}
                              />
                            );
                          })}
                        </div>

                        {/* Score */}
                        <span className={`text-[10px] font-mono shrink-0 ${
                          report.score >= 8 ? 'text-green-500' :
                          report.score >= 5 ? 'text-amber-500' : 'text-red-500'
                        }`}>
                          {report.score >= 0 ? report.score : '—'}
                        </span>

                        {/* Jump to frame */}
                        <button
                          onClick={(e) => { e.stopPropagation(); jumpToBeat(report.pointId); }}
                          className="text-[10px] text-zinc-600 hover:text-cyan-400 transition-colors shrink-0"
                          title="Jump to this frame"
                        >
                          →
                        </button>
                      </button>

                      {/* Expanded: match bar + Isaac vs Beat + issues */}
                      {expanded && (
                        <div className="pl-14 pr-5 pb-3 space-y-2">
                          {/* Match ratio bar */}
                          <div className="flex items-center gap-2">
                            <span className="text-[9px] text-zinc-600 w-12 shrink-0">Match</span>
                            <div className="flex-1 h-1.5 bg-zinc-800 rounded-full overflow-hidden">
                              <div
                                className={`h-full rounded-full transition-all ${
                                  report.matchRatio >= 0.7 ? 'bg-green-500' :
                                  report.matchRatio >= 0.4 ? 'bg-amber-500' : 'bg-red-500'
                                }`}
                                style={{ width: `${report.matchRatio * 100}%` }}
                              />
                            </div>
                            <span className="text-[9px] font-mono text-zinc-500 w-8 text-right">
                              {(report.matchRatio * 100).toFixed(0)}%
                            </span>
                          </div>

                          {/* Isaac vs Beat comparison */}
                          <div className="grid grid-cols-2 gap-2">
                            <div className="rounded-lg bg-zinc-800/50 p-2">
                              <span className="text-[9px] font-semibold text-cyan-500 uppercase tracking-wider">Isaac Sees</span>
                              <p className="text-[10px] text-zinc-400 mt-1 line-clamp-4">{report.isaacDescription}</p>
                            </div>
                            <div className="rounded-lg bg-zinc-800/50 p-2">
                              <span className="text-[9px] font-semibold text-amber-500 uppercase tracking-wider">Beat Expects</span>
                              <p className="text-[10px] text-zinc-400 mt-1 line-clamp-4">{report.beatText}</p>
                            </div>
                          </div>

                          {/* Issues as edit parameters */}
                          <div className="space-y-1.5">
                          {issues.map((issue, idx) => {
                            const style = ISSUE_STYLES[issue.type];
                            return (
                              <div
                                key={idx}
                                className={`flex items-start gap-2 px-3 py-1.5 rounded-lg ${style.bg}`}
                              >
                                <style.icon className={`h-3 w-3 mt-0.5 shrink-0 ${style.color}`} />
                                <div className="flex-1 min-w-0">
                                  <div className="flex items-center gap-2">
                                    <span className={`text-[10px] font-semibold uppercase ${style.color}`}>
                                      {style.label}
                                    </span>
                                    <span className={`w-1.5 h-1.5 rounded-full ${SEVERITY_DOTS[issue.severity]}`} />
                                    <span className="text-[9px] text-zinc-600">{issue.severity}</span>
                                    {issue.entity && (
                                      <span className="text-[10px] text-zinc-400 font-mono">
                                        {issue.entity}
                                      </span>
                                    )}
                                  </div>
                                  <p className="text-xs text-zinc-300 mt-0.5">{issue.description}</p>
                                  {issue.linkedFrames.length > 0 && (
                                    <p className="text-[9px] text-zinc-600 mt-0.5">
                                      Linked: {issue.linkedFrames.length} adjacent frame(s)
                                    </p>
                                  )}
                                </div>
                              </div>
                            );
                          })}
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
