/**
 * ContinuityReport — CLR-008
 * Displays continuity conflicts and fix suggestions.
 */
import { useState, useEffect } from 'react';
import { api } from '../../ipc/renderer-api';
import { cn } from '../../lib/utils';
import type { ContinuityConflict, FixSuggestion } from '../../types/electron';

export function ContinuityReport() {
  const [conflicts, setConflicts] = useState<ContinuityConflict[]>([]);
  const [suggestions, setSuggestions] = useState<Map<string, FixSuggestion>>(new Map());
  const [loading, setLoading] = useState(false);
  const [suggestingFixes, setSuggestingFixes] = useState(false);

  const runCheck = async () => {
    setLoading(true);
    try {
      const result = await api.continuity.check();
      setConflicts(result.conflicts);
      setSuggestions(new Map());
    } catch { setConflicts([]); }
    setLoading(false);
  };

  const handleSuggestFixes = async () => {
    if (conflicts.length === 0) return;
    setSuggestingFixes(true);
    try {
      const result = await api.continuity.suggestFixes(conflicts);
      const map = new Map<string, FixSuggestion>();
      for (const s of result.suggestions) {
        map.set(s.conflictId, s);
      }
      setSuggestions(map);
    } catch { /* no suggestions */ }
    setSuggestingFixes(false);
  };

  const severityColor: Record<string, string> = {
    high: 'bg-red-500/10 border-red-500/20 text-red-400',
    medium: 'bg-yellow-500/10 border-yellow-500/20 text-yellow-400',
    low: 'bg-blue-500/10 border-blue-500/20 text-blue-400',
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <h3 className="text-sm font-semibold text-text-primary">Continuity Check</h3>
        <button
          onClick={runCheck}
          disabled={loading}
          className="px-3 py-1 text-xs bg-accent text-white rounded-lg hover:bg-accent/90 disabled:opacity-50 transition-colors"
        >
          {loading ? 'Checking...' : 'Run Check'}
        </button>
        {conflicts.length > 0 && (
          <button
            onClick={handleSuggestFixes}
            disabled={suggestingFixes}
            className="px-3 py-1 text-xs text-accent border border-accent/30 rounded-lg hover:bg-accent/10 disabled:opacity-50 transition-colors"
          >
            {suggestingFixes ? 'Getting fixes...' : 'Suggest Fixes'}
          </button>
        )}
      </div>

      {conflicts.length === 0 && !loading && (
        <p className="text-xs text-text-muted">No conflicts detected. Your story is consistent.</p>
      )}

      {conflicts.map((c) => {
        const fix = suggestions.get(c.id);
        return (
          <div
            key={c.id}
            className={cn('border rounded-lg p-3 text-xs', severityColor[c.severity] ?? severityColor.low)}
          >
            <div className="flex items-start justify-between gap-2 mb-1">
              <span className="font-medium">{c.reason}</span>
              <span className="shrink-0 text-[10px] uppercase opacity-70">{c.severity}</span>
            </div>
            {c.oldValue && c.newValue && (
              <div className="text-[10px] opacity-70 mb-1">
                <span className="line-through">{c.oldValue.slice(0, 60)}</span>
                {' → '}
                <span>{c.newValue.slice(0, 60)}</span>
              </div>
            )}
            {fix && (
              <div className="mt-2 p-2 bg-bg-tertiary rounded text-text-secondary">
                <span className="font-medium text-accent">{fix.fixType}:</span>{' '}
                {fix.suggestion}
                <span className="ml-2 text-[10px] text-text-muted">
                  ({(fix.confidence * 100).toFixed(0)}% confidence)
                </span>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
