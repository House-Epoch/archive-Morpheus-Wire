/**
 * DETAILS PANEL — Bottom panel that opens when a TensionNode is selected.
 *
 * LEFT:  Large editable textarea for blockText
 * RIGHT: Board image panel (placeholder for Nano Banana 2 reference frame)
 * FOOTER: Execute (Grok) / Execute (Opus) / Write Manually buttons
 */

import React, { useCallback, useRef, useEffect } from 'react';
import { Play, Pencil, X, Image as ImageIcon } from 'lucide-react';
import type { TensionBlock, OutlineBlockStatus } from './TensionNode';

interface DetailsPanelProps {
  block: TensionBlock;
  threadColor: string;
  onBlockTextChange: (blockId: string, text: string) => void;
  onExecute: (blockId: string, engine: 'grok' | 'opus') => void;
  onWriteManually: (blockId: string) => void;
  onAcceptSuggested?: (blockId: string) => void;
  onDismissSuggested?: (blockId: string, projectionResultId?: string | null) => void;
  onClose: () => void;
}

const STATUS_LABEL: Record<OutlineBlockStatus, { text: string; color: string }> = {
  outline:   { text: 'Outline',   color: 'text-red-400' },
  committed: { text: 'Committed', color: 'text-green-400' },
  stale:     { text: 'Stale',     color: 'text-yellow-400' },
  suggested: { text: 'Suggested', color: 'text-gray-400' },
};

export default function DetailsPanel({
  block,
  threadColor,
  onBlockTextChange,
  onExecute,
  onWriteManually,
  onAcceptSuggested,
  onDismissSuggested,
  onClose,
}: DetailsPanelProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Auto-grow textarea
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    const minHeight = 4 * 24; // 4 lines at ~24px line height
    el.style.height = Math.max(minHeight, el.scrollHeight) + 'px';
  }, [block.blockText]);

  const handleTextChange = useCallback((e: React.ChangeEvent<HTMLTextAreaElement>) => {
    onBlockTextChange(block.id, e.target.value);
  }, [block.id, onBlockTextChange]);

  const statusInfo = STATUS_LABEL[block.status] ?? STATUS_LABEL.outline;
  const isOutline = block.status === 'outline';
  const isSuggested = block.status === 'suggested';

  return (
    <div className="border-t border-[#1a1a1a] bg-[#0e0e0e] flex flex-col">
      {/* Header bar */}
      <div className="flex items-center justify-between px-4 py-2 border-b border-[#1a1a1a]">
        <div className="flex items-center gap-3">
          <div
            className="w-3 h-3 rounded-full"
            style={{ backgroundColor: threadColor }}
          />
          <span className="text-sm font-medium text-gray-300">
            {block.title || 'Outline Block'}
          </span>
          <span className={`text-xs ${statusInfo.color}`}>
            {statusInfo.text}
          </span>
          <span className="text-xs text-gray-600">
            Tension: {block.tensionTarget.toFixed(2)}
          </span>
        </div>
        <button
          onClick={onClose}
          className="p-1 text-gray-500 hover:text-gray-300 transition-colors"
          title="Close details"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Body: text editor + board image */}
      <div className="flex flex-1 min-h-0">
        {/* LEFT: Editable textarea */}
        <div className="flex-1 p-4">
          <textarea
            ref={textareaRef}
            value={block.blockText}
            onChange={handleTextChange}
            placeholder="Describe what happens in this beat..."
            className="w-full bg-transparent text-gray-200 placeholder:text-gray-600 text-base leading-relaxed resize-none outline-none border border-[#1a1a1a] rounded-lg p-3 focus:border-green-500/40 transition-colors"
            style={{ fontSize: '16px', minHeight: '96px' }}
          />
        </div>

        {/* RIGHT: Board image placeholder */}
        <div className="w-64 border-l border-[#1a1a1a] p-4 flex flex-col items-center justify-center gap-2">
          <div className="w-full aspect-video bg-[#111] border border-[#1a1a1a] rounded-lg flex flex-col items-center justify-center gap-2">
            <ImageIcon className="w-8 h-8 text-gray-700" />
            <span className="text-[10px] text-gray-600 text-center px-2">
              Reference Frame
            </span>
          </div>
          <span className="text-[10px] text-gray-600">Nano Banana 2 Board</span>
        </div>
      </div>

      {/* Footer: action buttons */}
      <div className="flex items-center gap-2 px-4 py-3 border-t border-[#1a1a1a]">
        {isOutline && (
          <>
            <button
              onClick={() => onExecute(block.id, 'grok')}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-red-400 bg-red-500/10 border border-red-500/20 rounded-md hover:bg-red-500/20 transition-colors"
            >
              <Play className="w-3.5 h-3.5" />
              Execute (Grok)
            </button>
            <button
              onClick={() => onExecute(block.id, 'opus')}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-purple-400 bg-purple-500/10 border border-purple-500/20 rounded-md hover:bg-purple-500/20 transition-colors"
            >
              <Play className="w-3.5 h-3.5" />
              Execute (Opus)
            </button>
            <button
              onClick={() => onWriteManually(block.id)}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-400 bg-gray-500/10 border border-gray-500/20 rounded-md hover:bg-gray-500/20 transition-colors"
            >
              <Pencil className="w-3.5 h-3.5" />
              Write Manually
            </button>
          </>
        )}

        {isSuggested && (
          <>
            <button
              onClick={() => onAcceptSuggested?.(block.id)}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-green-400 bg-green-500/10 border border-green-500/20 rounded-md hover:bg-green-500/20 transition-colors"
            >
              Accept Suggestion
            </button>
            <button
              onClick={() => onDismissSuggested?.(block.id, block.projectionResultId)}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-400 bg-gray-500/10 border border-gray-500/20 rounded-md hover:bg-gray-500/20 transition-colors"
            >
              Dismiss
            </button>
          </>
        )}

        {/* Stats on the right */}
        <div className="ml-auto flex items-center gap-3 text-[10px] text-gray-600">
          {block.beatCount != null && <span>{block.beatCount} beats</span>}
          {block.wordCount != null && <span>{((block.wordCount) / 1000).toFixed(1)}k words</span>}
        </div>
      </div>
    </div>
  );
}
