/**
 * OUTLINE BLOCK CARD — Compact card for a single outline block in the Thread Matrix.
 *
 * Three visual states:
 * - RED   (outline):   Block text snippet, hover actions: Execute / Write Manually / Edit Outline
 * - GREEN (committed): Title + thread tag + beat count + word count. Click opens Script View.
 * - YELLOW (stale):    Committed but prose drifted. Diff icon, hover: Review Drift / Re-sync / Accept Drift
 */

import React, { useState } from 'react';
import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import {
  Play,
  Pencil,
  FileText,
  GitCompareArrows,
  RefreshCw,
  Check,
  GripVertical,
} from 'lucide-react';

// ============================================================
// TYPES
// ============================================================

export type OutlineBlockStatus = 'outline' | 'committed' | 'stale';

export interface OutlineBlock {
  id: string;
  threadId: string;
  columnId: string;
  status: OutlineBlockStatus;
  /** Outline text / block title */
  blockText: string;
  /** Title for committed blocks */
  title?: string;
  /** Beat count when committed */
  beatCount?: number;
  /** Word count of committed prose */
  wordCount?: number;
  /** Ordinal within the cell */
  ordinal?: number;
}

interface OutlineBlockCardProps {
  block: OutlineBlock;
  threadColor: string;
  onExecute: () => void;
  onUpdate: (data: Partial<OutlineBlock>) => void;
  isDragOverlay?: boolean;
}

// ============================================================
// STATUS CONFIG
// ============================================================

const STATUS_BORDER: Record<OutlineBlockStatus, string> = {
  outline: 'border-red-500/40',
  committed: 'border-green-500/40',
  stale: 'border-yellow-500/40',
};

const STATUS_BG_HOVER: Record<OutlineBlockStatus, string> = {
  outline: 'hover:border-red-500/70',
  committed: 'hover:border-green-500/70',
  stale: 'hover:border-yellow-500/70',
};

const STATUS_GLOW: Record<OutlineBlockStatus, string> = {
  outline: 'shadow-red-500/5',
  committed: 'shadow-green-500/5',
  stale: 'shadow-yellow-500/5',
};

// ============================================================
// COMPONENT
// ============================================================

export default function OutlineBlockCard({
  block,
  threadColor,
  onExecute,
  onUpdate,
  isDragOverlay = false,
}: OutlineBlockCardProps) {
  const [hovered, setHovered] = useState(false);

  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: block.id, disabled: isDragOverlay });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.4 : 1,
  };

  const truncate = (text: string, maxLen: number) =>
    text.length > maxLen ? text.slice(0, maxLen) + '...' : text;

  return (
    <div
      ref={setNodeRef}
      style={isDragOverlay ? undefined : style}
      {...(isDragOverlay ? {} : attributes)}
      className={`
        group relative rounded border bg-[#111] shadow-sm
        ${STATUS_BORDER[block.status]}
        ${STATUS_BG_HOVER[block.status]}
        ${STATUS_GLOW[block.status]}
        ${isDragOverlay ? 'shadow-lg ring-1 ring-green-500/20 scale-105' : ''}
        transition-all duration-150 mb-1.5 last:mb-0
      `}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      {/* Drag handle */}
      <div
        {...(isDragOverlay ? {} : listeners)}
        className="absolute top-1 left-0.5 opacity-0 group-hover:opacity-40 cursor-grab transition-opacity"
      >
        <GripVertical className="w-3 h-3 text-gray-500" />
      </div>

      {/* Content */}
      <div className="px-2.5 py-1.5 pl-4">
        {/* ---- RED: Outline state ---- */}
        {block.status === 'outline' && (
          <>
            <p className="text-[11px] text-gray-400 leading-snug">
              {truncate(block.blockText, 80)}
            </p>

            {/* Hover actions */}
            {hovered && (
              <div className="flex items-center gap-1 mt-1.5">
                <button
                  onClick={(e) => { e.stopPropagation(); onExecute(); }}
                  className="flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] text-red-400 bg-red-500/10 rounded hover:bg-red-500/20 transition-colors"
                  title="Execute — generate prose from outline"
                >
                  <Play className="w-2.5 h-2.5" /> Execute
                </button>
                <button
                  onClick={(e) => { e.stopPropagation(); onUpdate({ status: 'committed' }); }}
                  className="flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] text-gray-400 bg-gray-500/10 rounded hover:bg-gray-500/20 transition-colors"
                  title="Write manually"
                >
                  <Pencil className="w-2.5 h-2.5" /> Write
                </button>
                <button
                  onClick={(e) => { e.stopPropagation(); }}
                  className="flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] text-gray-400 bg-gray-500/10 rounded hover:bg-gray-500/20 transition-colors"
                  title="Edit outline text"
                >
                  <FileText className="w-2.5 h-2.5" /> Edit
                </button>
              </div>
            )}
          </>
        )}

        {/* ---- GREEN: Committed state ---- */}
        {block.status === 'committed' && (
          <>
            <p className="text-[11px] text-gray-300 font-medium leading-snug truncate">
              {block.title || truncate(block.blockText, 50)}
            </p>
            <div className="flex items-center gap-2 mt-1">
              <span className="text-[10px] text-gray-500">
                {block.beatCount ?? 0} beats
              </span>
              <span className="text-[10px] text-gray-500">
                {((block.wordCount ?? 0) / 1000).toFixed(1)}k
              </span>
            </div>
          </>
        )}

        {/* ---- YELLOW: Stale state ---- */}
        {block.status === 'stale' && (
          <>
            <div className="flex items-center gap-1.5">
              <GitCompareArrows className="w-3 h-3 text-yellow-500/70 flex-shrink-0" />
              <p className="text-[11px] text-gray-300 font-medium leading-snug truncate">
                {block.title || truncate(block.blockText, 45)}
              </p>
            </div>
            <div className="flex items-center gap-2 mt-1">
              <span className="text-[10px] text-yellow-500/60">Drift detected</span>
              <span className="text-[10px] text-gray-500">
                {block.beatCount ?? 0} beats
              </span>
            </div>

            {/* Hover actions */}
            {hovered && (
              <div className="flex items-center gap-1 mt-1.5">
                <button
                  onClick={(e) => { e.stopPropagation(); }}
                  className="flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] text-yellow-400 bg-yellow-500/10 rounded hover:bg-yellow-500/20 transition-colors"
                  title="Review what changed"
                >
                  <GitCompareArrows className="w-2.5 h-2.5" /> Review
                </button>
                <button
                  onClick={(e) => { e.stopPropagation(); onExecute(); }}
                  className="flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] text-yellow-400 bg-yellow-500/10 rounded hover:bg-yellow-500/20 transition-colors"
                  title="Re-sync outline to match prose"
                >
                  <RefreshCw className="w-2.5 h-2.5" /> Re-sync
                </button>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    onUpdate({ status: 'committed' });
                  }}
                  className="flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] text-green-400 bg-green-500/10 rounded hover:bg-green-500/20 transition-colors"
                  title="Accept the drift as-is"
                >
                  <Check className="w-2.5 h-2.5" /> Accept
                </button>
              </div>
            )}
          </>
        )}
      </div>

      {/* Thread color pill at bottom */}
      <div
        className="h-[3px] rounded-b"
        style={{ backgroundColor: threadColor, opacity: 0.6 }}
      />
    </div>
  );
}
