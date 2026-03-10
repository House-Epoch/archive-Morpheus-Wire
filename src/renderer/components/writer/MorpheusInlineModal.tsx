/**
 * MorpheusInlineModal — CLR-012 Script inline AI assistant.
 * Triggered when user selects text in the GrainEditor and clicks "Ask Morpheus".
 * Uses the Input Judge to resolve context and provide suggestions.
 */
import { useMorpheusStore } from '../../stores/morpheus-store';
import { api } from '../../ipc/renderer-api';

export function MorpheusInlineModal() {
  const {
    showInlineModal, inlineSelection, inlinePointId,
    inlineSuggestion, inlineLoading,
    closeInlineModal, setInlineSuggestion, setInlineLoading,
  } = useMorpheusStore();

  if (!showInlineModal) return null;

  const handleAsk = async (intent: string) => {
    if (!inlineSelection) return;
    setInlineLoading(true);
    try {
      const query = `${intent}: "${inlineSelection}"`;
      const result = await api.context.resolve(query, {
        pointId: inlinePointId ?? undefined,
        maxResponseTokens: 512,
      });
      setInlineSuggestion(result.response);
    } catch {
      setInlineSuggestion('Error: Could not get a response. Check your LLM connection.');
    }
    setInlineLoading(false);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div className="bg-bg-secondary border border-border rounded-xl w-full max-w-lg p-5 shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-bold text-text-primary flex items-center gap-2">
            <span className="text-purple-400">&#9672;</span> Ask Morpheus
          </h3>
          <button onClick={closeInlineModal} className="text-text-muted hover:text-text-primary text-lg">
            &times;
          </button>
        </div>

        {/* Selected text */}
        <div className="bg-bg-tertiary rounded-lg p-3 mb-3 text-xs text-text-secondary max-h-20 overflow-y-auto">
          <span className="text-text-muted mr-1">Selected:</span>
          &ldquo;{inlineSelection?.slice(0, 300)}&rdquo;
        </div>

        {/* Quick actions */}
        {!inlineSuggestion && !inlineLoading && (
          <div className="grid grid-cols-2 gap-2 mb-3">
            {[
              { label: 'Improve dialogue', intent: 'Suggest improved dialogue for this passage' },
              { label: 'Check continuity', intent: 'Check this passage for continuity issues with the project context' },
              { label: 'Expand scene', intent: 'Suggest how to expand and add more detail to this passage' },
              { label: 'Alternative take', intent: 'Provide an alternative version of this passage with a different tone' },
            ].map((action) => (
              <button
                key={action.label}
                onClick={() => handleAsk(action.intent)}
                className="px-3 py-2 text-xs text-text-secondary bg-bg-tertiary hover:bg-accent/10 hover:text-accent border border-border rounded-lg transition-colors text-left"
              >
                {action.label}
              </button>
            ))}
          </div>
        )}

        {/* Loading */}
        {inlineLoading && (
          <div className="py-6 text-center">
            <span className="text-sm text-text-muted animate-pulse">Morpheus is thinking...</span>
          </div>
        )}

        {/* Suggestion */}
        {inlineSuggestion && (
          <div className="mb-3">
            <div className="bg-bg-tertiary rounded-lg p-3 text-xs text-text-primary whitespace-pre-wrap max-h-48 overflow-y-auto">
              {inlineSuggestion}
            </div>
            <div className="flex gap-2 mt-2 justify-end">
              <button
                onClick={() => setInlineSuggestion(null)}
                className="px-3 py-1.5 text-xs text-text-muted hover:text-text-secondary transition-colors"
              >
                Try Again
              </button>
              <button
                onClick={() => {
                  navigator.clipboard.writeText(inlineSuggestion);
                  closeInlineModal();
                }}
                className="px-3 py-1.5 text-xs bg-accent text-white rounded-lg hover:bg-accent/90 transition-colors"
              >
                Copy & Close
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
