/**
 * PromptsView — CLR-024/018
 * Generates and displays writing prompts for beats in the current scope.
 */
import { useState } from 'react';
import { api } from '../../ipc/renderer-api';
import { useScopeStore } from '../../stores/scope-store';
import { cn } from '../../lib/utils';
import type { BeatPrompt } from '../../types/electron';

const PROMPT_TYPES = ['general', 'dialogue', 'visual', 'action', 'state'] as const;
type PromptType = (typeof PROMPT_TYPES)[number];

export function PromptsView() {
  const { focusedPointId } = useScopeStore();
  const [prompts, setPrompts] = useState<BeatPrompt[]>([]);
  const [generating, setGenerating] = useState(false);
  const [promptType, setPromptType] = useState<PromptType>('general');
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      const result = await api.prompt.generate(focusedPointId, {
        promptType,
        maxBeats: 12,
      });
      if (result) {
        setPrompts(result.prompts);
      }
    } catch {
      /* generation failed */
    }
    setGenerating(false);
  };

  const handleRegenerateSingle = async (pointId: string) => {
    try {
      const result = await api.prompt.single(pointId, promptType);
      if (result) {
        setPrompts((prev) =>
          prev.map((p) => (p.pointId === pointId ? result : p)),
        );
      }
    } catch {
      /* regeneration failed */
    }
  };

  const typeColors: Record<string, string> = {
    general: 'bg-accent/10 text-accent border-accent/20',
    dialogue: 'bg-purple-500/10 text-purple-400 border-purple-500/20',
    visual: 'bg-blue-500/10 text-blue-400 border-blue-500/20',
    action: 'bg-orange-500/10 text-orange-400 border-orange-500/20',
    state: 'bg-green-500/10 text-green-400 border-green-500/20',
  };

  return (
    <div className="space-y-4">
      {/* Controls */}
      <div className="flex items-center gap-3 flex-wrap">
        <h3 className="text-sm font-semibold text-text-primary">Writing Prompts</h3>

        {/* Type selector */}
        <div className="flex gap-1">
          {PROMPT_TYPES.map((t) => (
            <button
              key={t}
              onClick={() => setPromptType(t)}
              className={cn(
                'px-2 py-1 text-[10px] rounded-md border transition-colors capitalize',
                promptType === t
                  ? typeColors[t]
                  : 'border-border text-text-muted hover:text-text-secondary',
              )}
            >
              {t}
            </button>
          ))}
        </div>

        <button
          onClick={handleGenerate}
          disabled={generating}
          className="px-3 py-1 text-xs bg-accent text-white rounded-lg hover:bg-accent/90 disabled:opacity-50 transition-colors ml-auto"
        >
          {generating ? 'Generating...' : 'Generate Prompts'}
        </button>
      </div>

      {/* Empty state */}
      {prompts.length === 0 && !generating && (
        <div className="text-center py-12">
          <p className="text-sm text-text-muted mb-2">No prompts generated yet.</p>
          <p className="text-xs text-text-muted">
            Navigate to a scope level in Scripts, then click Generate Prompts.
          </p>
        </div>
      )}

      {/* Generating state */}
      {generating && (
        <div className="text-center py-12">
          <div className="inline-block w-6 h-6 border-2 border-accent/30 border-t-accent rounded-full animate-spin mb-2" />
          <p className="text-xs text-text-muted">Generating prompts for beats...</p>
        </div>
      )}

      {/* Prompt cards grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {prompts.map((p) => (
          <div
            key={p.pointId}
            className={cn(
              'border rounded-lg p-3 transition-colors cursor-pointer',
              expandedId === p.pointId
                ? 'border-accent/40 bg-bg-secondary'
                : 'border-border bg-bg-tertiary hover:border-border-hover',
            )}
            onClick={() => setExpandedId(expandedId === p.pointId ? null : p.pointId)}
          >
            {/* Header */}
            <div className="flex items-start justify-between gap-2 mb-2">
              <div className="min-w-0">
                <p className="text-xs font-medium text-text-primary truncate">{p.pointTitle}</p>
                <p className="text-[10px] text-text-muted truncate">{p.breadcrumb}</p>
              </div>
              <span
                className={cn(
                  'shrink-0 px-1.5 py-0.5 text-[9px] rounded border capitalize',
                  typeColors[p.promptType] ?? typeColors.general,
                )}
              >
                {p.promptType}
              </span>
            </div>

            {/* Prompt content */}
            <p
              className={cn(
                'text-xs text-text-secondary leading-relaxed',
                expandedId !== p.pointId && 'line-clamp-3',
              )}
            >
              {p.prompt}
            </p>

            {/* Actions (expanded) */}
            {expandedId === p.pointId && (
              <div className="flex items-center gap-2 mt-3 pt-2 border-t border-border">
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    handleRegenerateSingle(p.pointId);
                  }}
                  className="px-2 py-1 text-[10px] text-accent border border-accent/30 rounded hover:bg-accent/10 transition-colors"
                >
                  Regenerate
                </button>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    navigator.clipboard.writeText(p.prompt);
                  }}
                  className="px-2 py-1 text-[10px] text-text-muted border border-border rounded hover:text-text-secondary transition-colors"
                >
                  Copy
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
