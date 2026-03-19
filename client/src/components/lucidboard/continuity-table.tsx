import { useState, useMemo, useEffect, useCallback, useRef } from 'react';
import {
  useLucidboard, beatShotRequest,
  type ContinuityIssue, type BeatContinuityReport,
} from '../../lib/lucidboard-store';
import type { TimelineCard } from '../../lib/lucidboard-types';
import {
  AlertTriangle, Minus, Plus, Type, Eye, ScanEye, Loader2,
} from 'lucide-react';

// ── Edit check type styling (entity-selection-style pills) ──

type CheckType = 'remove' | 'alter' | 'missing' | 'extra' | 'spelling';

const CHECK_TYPE_CONFIG: Record<CheckType, {
  icon: typeof AlertTriangle;
  bg: string;
  border: string;
  text: string;
  activeBg: string;
  label: string;
}> = {
  remove:   { icon: Minus,         bg: 'bg-red-500/10',    border: 'border-red-500/40',    text: 'text-red-400',    activeBg: 'bg-red-500/20',    label: 'Remove' },
  alter:    { icon: AlertTriangle, bg: 'bg-amber-500/10',  border: 'border-amber-500/40',  text: 'text-amber-400',  activeBg: 'bg-amber-500/20',  label: 'Alter' },
  missing:  { icon: Eye,           bg: 'bg-blue-500/10',   border: 'border-blue-500/40',   text: 'text-blue-400',   activeBg: 'bg-blue-500/20',   label: 'Missing' },
  extra:    { icon: Plus,          bg: 'bg-purple-500/10', border: 'border-purple-500/40', text: 'text-purple-400', activeBg: 'bg-purple-500/20', label: 'Extra' },
  spelling: { icon: Type,          bg: 'bg-orange-500/10', border: 'border-orange-500/40', text: 'text-orange-400', activeBg: 'bg-orange-500/20', label: 'Spelling' },
};

const ALL_CHECK_TYPES: CheckType[] = ['remove', 'alter', 'missing', 'extra', 'spelling'];

const SEVERITY_DOTS: Record<string, string> = {
  high: 'bg-red-500',
  medium: 'bg-amber-500',
  low: 'bg-zinc-500',
};

interface ContinuityTableProps {
  card: TimelineCard;
}

export function ContinuityTable({ card }: ContinuityTableProps) {
  const { getContinuityResult, setContinuityResult } = useLucidboard();
  const [activeTypes, setActiveTypes] = useState<Set<CheckType>>(new Set(ALL_CHECK_TYPES));
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Track which card IDs we've already analyzed to avoid re-triggering
  const analyzedRef = useRef<Set<string>>(new Set());

  const result = getContinuityResult();

  // Find report for this beat (from the sweep result cache)
  const report: BeatContinuityReport | undefined = useMemo(() => {
    if (!result) return undefined;
    return result.reports.find(r => r.pointId === card.pointId);
  }, [result, card.pointId]);

  // Auto-analyze this beat's image when selected (if no report exists yet)
  const analyzeThisBeat = useCallback(async () => {
    // Need a real card ID (not placeholder) and an image to analyze
    if (!card.imageUrl || card.id.startsWith('placeholder-')) return;
    if (analyzedRef.current.has(card.id)) return;
    // Skip if a report already exists in the store for this beat
    const existing = getContinuityResult();
    if (existing?.reports.some(r => r.pointId === card.pointId)) return;
    analyzedRef.current.add(card.id);

    setAnalyzing(true);
    setError(null);

    try {
      const beatReport = await beatShotRequest<BeatContinuityReport>(
        `/beat-shots/${card.id}/continuity`,
        { method: 'POST' },
      );

      // Merge into existing sweep result (or create a new one)
      const existing = getContinuityResult();
      if (existing) {
        // Replace or append this beat's report
        const filtered = existing.reports.filter(r => r.pointId !== card.pointId);
        filtered.push(beatReport);
        const allIssues = filtered.flatMap(r => r.issues);
        setContinuityResult({
          ...existing,
          reports: filtered,
          issues: allIssues,
          analyzedFrames: filtered.length,
          summary: buildSummary(filtered),
        });
      } else {
        setContinuityResult({
          sourceId: '',
          totalFrames: 1,
          analyzedFrames: 1,
          issues: beatReport.issues,
          reports: [beatReport],
          summary: buildSummary([beatReport]),
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Analysis failed');
    } finally {
      setAnalyzing(false);
    }
  }, [card.id, card.pointId, card.imageUrl, getContinuityResult, setContinuityResult]);

  // Analysis is now button-triggered only — no auto-analyze on card selection

  const toggleType = (type: CheckType) => {
    setActiveTypes(prev => {
      const next = new Set(prev);
      if (next.has(type)) {
        next.delete(type);
      } else {
        next.add(type);
      }
      return next;
    });
  };

  // Filter issues by active types
  const filteredIssues: ContinuityIssue[] = useMemo(() => {
    if (!report) return [];
    return report.issues.filter(i => activeTypes.has(i.type));
  }, [report, activeTypes]);

  return (
    <div className="p-3 space-y-3 h-full flex flex-col">
      {/* Header */}
      <div className="flex items-center gap-2">
        <ScanEye className="h-3.5 w-3.5 text-cyan-400" />
        <h3 className="text-sm font-semibold text-zinc-200">{card.label}</h3>
        {report && (
          <span className={`text-[10px] font-mono ml-auto ${
            report.score >= 8 ? 'text-green-400' :
            report.score >= 5 ? 'text-amber-400' : 'text-red-400'
          }`}>
            Score: {report.score}/10
          </span>
        )}
      </div>

      {/* Beat metadata pills */}
      <div className="flex flex-wrap gap-1.5">
        {card.camera && (
          <span className="px-2 py-0.5 rounded-full bg-secondary text-[10px] text-muted-foreground">
            {card.camera}
          </span>
        )}
        {card.location && (
          <span className="px-2 py-0.5 rounded-full bg-secondary text-[10px] text-muted-foreground">
            {card.location}
          </span>
        )}
        {card.characters.length > 0 && (
          <span className="px-2 py-0.5 rounded-full bg-secondary text-[10px] text-muted-foreground">
            {card.characters.join(', ')}
          </span>
        )}
      </div>

      {/* Edit check type toggles — entity-selection style */}
      <div className="space-y-1">
        <span className="text-[9px] font-semibold text-zinc-500 uppercase tracking-wider">
          Edit Check Types
        </span>
        <div className="flex flex-wrap gap-1.5">
          {ALL_CHECK_TYPES.map(type => {
            const cfg = CHECK_TYPE_CONFIG[type];
            const isActive = activeTypes.has(type);
            const issueCount = report?.issues.filter(i => i.type === type).length ?? 0;
            const Icon = cfg.icon;
            return (
              <button
                key={type}
                onClick={() => toggleType(type)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border transition-all ${
                  isActive
                    ? `${cfg.activeBg} ${cfg.border} ${cfg.text}`
                    : 'bg-[#1a1a1a] border-zinc-700/50 text-zinc-600 hover:text-zinc-400'
                }`}
              >
                <Icon className="h-3 w-3" />
                {cfg.label}
                {issueCount > 0 && (
                  <span className={`ml-0.5 px-1.5 py-0 rounded-full text-[9px] font-bold ${
                    isActive ? cfg.activeBg : 'bg-zinc-800'
                  }`}>
                    {issueCount}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* Analyzing state */}
      {analyzing && (
        <div className="flex-1 flex items-center justify-center">
          <div className="text-center space-y-2">
            <Loader2 className="h-6 w-6 mx-auto text-cyan-400 animate-spin" />
            <p className="text-xs text-zinc-400">Analyzing frame with Isaac 0.1…</p>
            <p className="text-[10px] text-zinc-600">Comparing image against beat text</p>
          </div>
        </div>
      )}

      {/* Error state */}
      {error && !analyzing && (
        <div className="flex-1 flex items-center justify-center">
          <div className="text-center space-y-2">
            <ScanEye className="h-8 w-8 mx-auto text-red-500/50" />
            <p className="text-xs text-red-400">{error}</p>
            <button
              onClick={() => { analyzedRef.current.delete(card.id); analyzeThisBeat(); }}
              className="text-[10px] text-zinc-500 hover:text-cyan-400 underline"
            >
              Retry
            </button>
          </div>
        </div>
      )}

      {/* No image — can't analyze */}
      {!report && !analyzing && !error && !card.imageUrl && (
        <div className="flex-1 flex items-center justify-center">
          <div className="text-center space-y-2">
            <ScanEye className="h-8 w-8 mx-auto text-zinc-700" />
            <p className="text-xs text-zinc-500">No image to analyze.</p>
            <p className="text-[10px] text-zinc-600">Generate a frame first.</p>
          </div>
        </div>
      )}

      {/* Placeholder card — need real beatShotId */}
      {!report && !analyzing && !error && card.imageUrl && card.id.startsWith('placeholder-') && (
        <div className="flex-1 flex items-center justify-center">
          <div className="text-center space-y-2">
            <ScanEye className="h-8 w-8 mx-auto text-zinc-700" />
            <p className="text-xs text-zinc-500">Awaiting beat shot record.</p>
            <p className="text-[10px] text-zinc-600">Re-generate to create a tracked frame.</p>
          </div>
        </div>
      )}

      {/* Ready to analyze — button trigger */}
      {!report && !analyzing && !error && card.imageUrl && !card.id.startsWith('placeholder-') && (
        <div className="flex-1 flex items-center justify-center">
          <div className="text-center space-y-2">
            <ScanEye className="h-8 w-8 mx-auto text-cyan-500/50" />
            <button
              onClick={() => { analyzedRef.current.delete(card.id); analyzeThisBeat(); }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-cyan-500/10 text-cyan-400 rounded-lg hover:bg-cyan-500/20 transition-colors text-xs font-medium border border-cyan-500/20"
            >
              <ScanEye className="h-3.5 w-3.5" />
              Analyze Frame
            </button>
            <p className="text-[10px] text-zinc-600">Compare image against beat text with Grok Vision</p>
          </div>
        </div>
      )}

      {/* Report content */}
      {report && !analyzing && (
        <div className="flex-1 overflow-y-auto space-y-3">
          {/* Match ratio bar */}
          <div className="flex items-center gap-2">
            <span className="text-[9px] text-zinc-600 w-10 shrink-0">Match</span>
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

          {/* Issues table */}
          {filteredIssues.length === 0 ? (
            <div className="py-4 text-center text-[11px] text-zinc-600">
              {report.issues.length === 0
                ? 'No issues detected — frame passes continuity.'
                : 'No issues match active filters.'}
            </div>
          ) : (
            <div className="space-y-1.5">
              {filteredIssues.map((issue, idx) => {
                const cfg = CHECK_TYPE_CONFIG[issue.type];
                const Icon = cfg.icon;
                return (
                  <div
                    key={idx}
                    className={`flex items-start gap-2 px-3 py-2 rounded-lg ${cfg.bg} border ${cfg.border}`}
                  >
                    <Icon className={`h-3 w-3 mt-0.5 shrink-0 ${cfg.text}`} />
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <span className={`text-[10px] font-semibold uppercase ${cfg.text}`}>
                          {cfg.label}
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
          )}

          {/* Re-analyze button */}
          <button
            onClick={() => { analyzedRef.current.delete(card.id); analyzeThisBeat(); }}
            className="text-[10px] text-zinc-600 hover:text-cyan-400 transition-colors"
          >
            Re-analyze this frame
          </button>
        </div>
      )}
    </div>
  );
}

/** Build summary counts from a list of reports. */
function buildSummary(reports: BeatContinuityReport[]) {
  const counts = { removes: 0, alters: 0, missing: 0, extra: 0, spelling: 0 };
  for (const r of reports) {
    for (const issue of r.issues) {
      if (issue.type === 'remove') counts.removes++;
      else if (issue.type === 'alter') counts.alters++;
      else if (issue.type === 'missing') counts.missing++;
      else if (issue.type === 'extra') counts.extra++;
      else if (issue.type === 'spelling') counts.spelling++;
    }
  }
  const valid = reports.filter(r => r.score >= 0);
  const avgScore = valid.length > 0 ? valid.reduce((a, b) => a + b.score, 0) / valid.length : 0;
  const avgMatchRatio = valid.length > 0 ? valid.reduce((a, b) => a + b.matchRatio, 0) / valid.length : 0;
  return {
    ...counts,
    avgScore: Math.round(avgScore * 10) / 10,
    avgMatchRatio: Math.round(avgMatchRatio * 1000) / 1000,
  };
}
