/**
 * PENDING REVIEW QUEUE — Low-Confidence Beat Review
 *
 * Displays beats that the tagger detected with low confidence (<0.7).
 * Writer can review and confirm/reject/reassign entity.
 *
 * Queue listens to Script View mutations — when the prose underlying
 * a pending beat changes, the record is silently dropped.
 */

import React, { useState, useEffect } from 'react';
import {
  AlertCircle, Check, X, UserPlus, ChevronDown, ChevronUp,
} from 'lucide-react';
import { BEAT_TYPE_COLORS } from './beat-decorations';

interface PendingBeat {
  id: string;
  beatId: string;
  type: string;
  itemName: string;
  verb: string;
  objectText?: string;
  confidence: number;
  rawText: string;
  suggestion: string;
}

interface PendingQueueProps {
  /** Pending beats to review */
  pendingBeats: PendingBeat[];
  /** Confirm a pending beat */
  onConfirm: (pendingId: string) => void;
  /** Reject a pending beat */
  onReject: (pendingId: string) => void;
  /** Reassign entity for a pending beat */
  onReassign: (pendingId: string, entityId: string) => void;
  /** Navigate to the prose location of a pending beat */
  onNavigate: (offset: number) => void;
}

export default function PendingQueue({
  pendingBeats,
  onConfirm,
  onReject,
  onReassign,
  onNavigate,
}: PendingQueueProps) {
  const [isExpanded, setIsExpanded] = useState(false);

  if (pendingBeats.length === 0) return null;

  return (
    <div className="border-t border-slate-800 bg-slate-900/50">
      {/* Header */}
      <button
        onClick={() => setIsExpanded(!isExpanded)}
        className="w-full flex items-center justify-between px-4 py-2 hover:bg-slate-800/30 transition-colors"
      >
        <div className="flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5 text-amber-400" />
          <span className="text-xs text-amber-400/80 font-medium">
            {pendingBeats.length} beat{pendingBeats.length !== 1 ? 's' : ''} need review
          </span>
        </div>
        {isExpanded
          ? <ChevronDown className="w-3.5 h-3.5 text-slate-500" />
          : <ChevronUp className="w-3.5 h-3.5 text-slate-500" />
        }
      </button>

      {/* Queue items */}
      {isExpanded && (
        <div className="max-h-60 overflow-y-auto">
          {pendingBeats.map((beat) => {
            const colors = BEAT_TYPE_COLORS[beat.type] || BEAT_TYPE_COLORS.action;

            return (
              <div
                key={beat.id}
                className="flex items-start gap-3 px-4 py-2.5 border-t border-slate-800/50 hover:bg-slate-800/20 transition-colors group"
              >
                {/* Type badge */}
                <span
                  className="text-[9px] uppercase tracking-wider px-1.5 py-0.5 rounded mt-0.5 whitespace-nowrap"
                  style={{
                    backgroundColor: colors.bg,
                    color: colors.text,
                    border: `1px solid ${colors.border}`,
                  }}
                >
                  {beat.type}
                </span>

                {/* Content */}
                <div className="flex-1 min-w-0">
                  <p className="text-xs text-slate-300 truncate">
                    <span className="text-slate-400">{beat.itemName}</span>
                    {' '}
                    <span className="text-slate-500">{beat.verb}</span>
                    {beat.objectText && (
                      <>
                        {' '}
                        <span className="text-slate-400">{beat.objectText}</span>
                      </>
                    )}
                  </p>
                  <p className="text-[10px] text-slate-500 mt-0.5 truncate italic">
                    "{beat.rawText.slice(0, 80)}{beat.rawText.length > 80 ? '...' : ''}"
                  </p>
                  {beat.suggestion && (
                    <p className="text-[10px] text-amber-400/60 mt-0.5">
                      {beat.suggestion}
                    </p>
                  )}
                </div>

                {/* Confidence */}
                <span className="text-[10px] text-slate-500 tabular-nums mt-0.5">
                  {Math.round(beat.confidence * 100)}%
                </span>

                {/* Actions */}
                <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity">
                  <button
                    onClick={() => onConfirm(beat.id)}
                    className="p-1 rounded text-slate-500 hover:text-green-400 hover:bg-green-500/10 transition-colors"
                    title="Confirm"
                  >
                    <Check className="w-3 h-3" />
                  </button>
                  <button
                    onClick={() => onReject(beat.id)}
                    className="p-1 rounded text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                    title="Reject"
                  >
                    <X className="w-3 h-3" />
                  </button>
                  <button
                    onClick={() => onReassign(beat.id, '')}
                    className="p-1 rounded text-slate-500 hover:text-blue-400 hover:bg-blue-500/10 transition-colors"
                    title="Reassign entity"
                  >
                    <UserPlus className="w-3 h-3" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
