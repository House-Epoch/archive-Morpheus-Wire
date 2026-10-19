/**
 * STAGING AREA — LLM-Generated Prose Preview
 *
 * Generated prose does NOT commit directly to the document.
 * It appears with a DISTINCT BACKGROUND COLOR (staging highlight).
 *
 * Actions:
 * - Edit: staged text is live-editable
 * - Accept: commits to document, auto-tagger parses immediately
 * - Reject: removes the staged text entirely
 * - Regenerate: request a new version
 */

import React, { useState } from 'react';
import { Check, X, RefreshCw, Pencil } from 'lucide-react';

interface StagingAreaProps {
  /** The generated prose text */
  generatedText: string;
  /** Generation ID for tracking */
  generationId: string;
  /** Whether the text is currently being generated (streaming) */
  isStreaming: boolean;
  /** Accept: commit to document */
  onAccept: (text: string) => void;
  /** Reject: remove entirely */
  onReject: () => void;
  /** Regenerate: request new version */
  onRegenerate: () => void;
}

export default function StagingArea({
  generatedText,
  generationId,
  isStreaming,
  onAccept,
  onReject,
  onRegenerate,
}: StagingAreaProps) {
  const [editedText, setEditedText] = useState(generatedText);
  const [isEditing, setIsEditing] = useState(false);

  // Update edited text when new generation streams in
  React.useEffect(() => {
    if (isStreaming) {
      setEditedText(generatedText);
    }
  }, [generatedText, isStreaming]);

  return (
    <div className="relative group border border-emerald-500/20 rounded-lg overflow-hidden bg-emerald-500/5 my-4">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-1.5 bg-emerald-500/10 border-b border-emerald-500/20">
        <span className="text-xs text-emerald-400/70 font-medium tracking-wide uppercase">
          {isStreaming ? 'Generating...' : 'Generated Draft'}
        </span>

        <div className="flex items-center gap-1">
          {/* Edit toggle */}
          <button
            onClick={() => setIsEditing(!isEditing)}
            className={`p-1 rounded transition-colors ${
              isEditing
                ? 'bg-emerald-500/20 text-emerald-400'
                : 'text-slate-400 hover:text-emerald-400'
            }`}
            title="Edit before accepting"
          >
            <Pencil className="w-3 h-3" />
          </button>

          {/* Regenerate */}
          <button
            onClick={onRegenerate}
            disabled={isStreaming}
            className="p-1 rounded text-slate-400 hover:text-amber-400 disabled:opacity-30 transition-colors"
            title="Regenerate"
          >
            <RefreshCw className={`w-3 h-3 ${isStreaming ? 'animate-spin' : ''}`} />
          </button>

          {/* Reject */}
          <button
            onClick={onReject}
            className="p-1 rounded text-slate-400 hover:text-red-400 transition-colors"
            title="Reject (Esc)"
          >
            <X className="w-3 h-3" />
          </button>

          {/* Accept */}
          <button
            onClick={() => onAccept(editedText)}
            disabled={isStreaming}
            className="p-1 rounded text-slate-400 hover:text-green-400 disabled:opacity-30 transition-colors"
            title="Accept (Enter)"
          >
            <Check className="w-3 h-3" />
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="px-4 py-3">
        {isEditing ? (
          <textarea
            value={editedText}
            onChange={(e) => setEditedText(e.target.value)}
            className="w-full bg-transparent text-slate-200 text-base leading-relaxed resize-none outline-none min-h-[100px]"
            autoFocus
          />
        ) : (
          <p className="text-slate-300 text-base leading-relaxed whitespace-pre-wrap">
            {editedText}
            {isStreaming && (
              <span className="inline-block w-1.5 h-4 bg-emerald-400/70 ml-0.5 animate-pulse" />
            )}
          </p>
        )}
      </div>

      {/* Keyboard shortcut hint */}
      <div className="px-3 py-1 text-[10px] text-slate-500 border-t border-emerald-500/10 flex gap-3">
        <span><kbd className="px-1 py-0.5 bg-slate-800 rounded text-[9px]">Enter</kbd> Accept</span>
        <span><kbd className="px-1 py-0.5 bg-slate-800 rounded text-[9px]">Esc</kbd> Reject</span>
        <span><kbd className="px-1 py-0.5 bg-slate-800 rounded text-[9px]">Tab</kbd> Edit</span>
      </div>
    </div>
  );
}
