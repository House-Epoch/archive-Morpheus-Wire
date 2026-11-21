/**
 * FLOATING TOOLBAR — Selection Action Bar
 *
 * Appears above text selection on mouseUp.
 * Contains formatting actions plus the Ask Actor (Morpheus) icon.
 *
 * Uses Floating UI to anchor the bar to the DOM selection range.
 * Tracks on scroll.
 *
 * NOT right-click/context menu. Floating toolbar pattern.
 */

import React, { useState, useEffect, useRef } from 'react';
import {
  useFloating,
  offset,
  flip,
  shift,
  autoUpdate,
} from '@floating-ui/react';
import { Bold, Italic, MessageCircle, Sparkles } from 'lucide-react';

interface FloatingToolbarProps {
  /** Whether toolbar is visible */
  isVisible: boolean;
  /** Virtual reference element (the selection rect) */
  referenceRect: DOMRect | null;
  /** Toggle bold on selection */
  onBold: () => void;
  /** Toggle italic on selection */
  onItalic: () => void;
  /** Open Ask Actor with selection */
  onAskActor: () => void;
  /** Generate prose continuation */
  onGenerate: () => void;
}

export default function FloatingToolbar({
  isVisible,
  referenceRect,
  onBold,
  onItalic,
  onAskActor,
  onGenerate,
}: FloatingToolbarProps) {
  const { refs, floatingStyles } = useFloating({
    placement: 'top',
    middleware: [
      offset(8),
      flip(),
      shift({ padding: 8 }),
    ],
  });

  // Update floating position when reference rect changes
  useEffect(() => {
    if (referenceRect && refs.floating.current) {
      refs.setReference({
        getBoundingClientRect: () => referenceRect,
      });
    }
  }, [referenceRect, refs]);

  if (!isVisible || !referenceRect) return null;

  return (
    <div
      ref={refs.setFloating}
      style={floatingStyles}
      className="z-50 flex items-center gap-0.5 px-1.5 py-1 bg-slate-800 border border-slate-700 rounded-lg shadow-xl animate-in fade-in slide-in-from-bottom-1 duration-150"
    >
      {/* Bold */}
      <ToolbarButton onClick={onBold} title="Bold (Ctrl+B)">
        <Bold className="w-3.5 h-3.5" />
      </ToolbarButton>

      {/* Italic */}
      <ToolbarButton onClick={onItalic} title="Italic (Ctrl+I)">
        <Italic className="w-3.5 h-3.5" />
      </ToolbarButton>

      {/* Divider */}
      <div className="w-px h-4 bg-slate-700 mx-0.5" />

      {/* Ask Actor (Morpheus) — Center icon per spec */}
      <ToolbarButton
        onClick={onAskActor}
        title="Ask Actor"
        className="text-purple-400 hover:text-purple-300 hover:bg-purple-500/10"
      >
        <MessageCircle className="w-3.5 h-3.5" />
      </ToolbarButton>

      {/* Divider */}
      <div className="w-px h-4 bg-slate-700 mx-0.5" />

      {/* Generate continuation */}
      <ToolbarButton
        onClick={onGenerate}
        title="Generate continuation"
        className="text-emerald-400 hover:text-emerald-300 hover:bg-emerald-500/10"
      >
        <Sparkles className="w-3.5 h-3.5" />
      </ToolbarButton>
    </div>
  );
}

// ============================================================
// BUTTON
// ============================================================

function ToolbarButton({
  onClick,
  title,
  children,
  className = '',
}: {
  onClick: () => void;
  title: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <button
      onClick={onClick}
      title={title}
      className={`p-1.5 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-700/50 transition-colors ${className}`}
    >
      {children}
    </button>
  );
}
