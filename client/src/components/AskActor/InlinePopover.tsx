/**
 * ASK ACTOR — INLINE OPINION POPOVER
 *
 * Floating popover states:
 * 1. Character selection (if ambiguous)
 * 2. Loading ("Marcus is thinking...")
 * 3. Resolution (streamed reaction with character color)
 * 4. Action footer: Insert to Draft (Enter), Move to Sidebar (Tab), Dismiss (Esc)
 *
 * Non-modal: writer can keep typing, popover pins to margin.
 */

import React, { useState, useEffect } from 'react';
import { MessageCircle, ArrowDown, ArrowRight, X, User } from 'lucide-react';

interface Character {
  id: string;
  name: string;
  color?: string;
  activeStates?: string[];
}

interface InlinePopoverProps {
  /** Characters available for reaction */
  characters: Character[];
  /** Whether the popover is visible */
  isVisible: boolean;
  /** Loading state */
  isLoading: boolean;
  /** The character's reaction text (streamed) */
  reactionText: string;
  /** Selected character (after selection or auto-select) */
  selectedCharacter: Character | null;
  /** Position to anchor the popover */
  position: { top: number; left: number } | null;
  /** Whether popover has been pinned to margin */
  isPinned: boolean;
  /** Callbacks */
  onSelectCharacter: (characterId: string) => void;
  onInsertToDraft: (text: string) => void;
  onMoveToSidebar: (text: string, characterId: string) => void;
  onDismiss: () => void;
}

export default function InlinePopover({
  characters,
  isVisible,
  isLoading,
  reactionText,
  selectedCharacter,
  position,
  isPinned,
  onSelectCharacter,
  onInsertToDraft,
  onMoveToSidebar,
  onDismiss,
}: InlinePopoverProps) {
  // Handle keyboard shortcuts
  useEffect(() => {
    if (!isVisible) return;

    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onDismiss();
      } else if (e.key === 'Enter' && reactionText && !isLoading) {
        e.preventDefault();
        onInsertToDraft(reactionText);
      } else if (e.key === 'Tab' && reactionText && !isLoading && selectedCharacter) {
        e.preventDefault();
        onMoveToSidebar(reactionText, selectedCharacter.id);
      }
    };

    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [isVisible, reactionText, isLoading, selectedCharacter, onDismiss, onInsertToDraft, onMoveToSidebar]);

  if (!isVisible) return null;

  const popoverStyle: React.CSSProperties = isPinned
    ? { position: 'fixed', top: position?.top ?? 100, right: 24, width: 320 }
    : { position: 'absolute', top: position?.top ?? 0, left: position?.left ?? 0, width: 320 };

  const charColor = selectedCharacter?.color || '#a855f7';

  return (
    <div
      style={popoverStyle}
      className="z-50 bg-slate-900 border border-slate-700 rounded-xl shadow-2xl overflow-hidden animate-in fade-in slide-in-from-bottom-2 duration-200"
    >
      {/* State 1: Character Selection (if ambiguous) */}
      {!selectedCharacter && characters.length > 1 && (
        <div className="p-3">
          <p className="text-xs text-slate-400 mb-2">Who's reacting?</p>
          <div className="flex gap-1.5">
            {characters.map(char => (
              <button
                key={char.id}
                onClick={() => onSelectCharacter(char.id)}
                className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-700 hover:border-purple-500/50 hover:bg-purple-500/5 transition-colors text-xs text-slate-300"
              >
                <User className="w-3 h-3" />
                {char.name}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* State 2: Loading */}
      {selectedCharacter && isLoading && !reactionText && (
        <div className="p-4 flex items-center gap-3">
          <div
            className="w-8 h-8 rounded-full flex items-center justify-center text-white text-xs font-bold"
            style={{ backgroundColor: charColor }}
          >
            {selectedCharacter.name[0]}
          </div>
          <div>
            <p className="text-sm text-slate-300">{selectedCharacter.name}</p>
            <p className="text-xs text-slate-500 animate-pulse">is thinking...</p>
          </div>
        </div>
      )}

      {/* State 3: Resolution (reaction text) */}
      {selectedCharacter && reactionText && (
        <>
          {/* Header */}
          <div className="flex items-center gap-2 px-3 py-2 border-b border-slate-800">
            <div
              className="w-6 h-6 rounded-full flex items-center justify-center text-white text-[10px] font-bold flex-shrink-0"
              style={{ backgroundColor: charColor }}
            >
              {selectedCharacter.name[0]}
            </div>
            <span className="text-xs font-medium text-slate-200">{selectedCharacter.name}</span>
            {selectedCharacter.activeStates && selectedCharacter.activeStates.length > 0 && (
              <span className="text-[9px] text-slate-500">
                ({selectedCharacter.activeStates.join(', ')})
              </span>
            )}
            <button
              onClick={onDismiss}
              className="ml-auto p-0.5 text-slate-600 hover:text-slate-400 transition-colors"
            >
              <X className="w-3 h-3" />
            </button>
          </div>

          {/* Body */}
          <div
            className="px-3 py-2.5 text-xs leading-relaxed max-h-48 overflow-y-auto"
            style={{
              color: `${charColor}cc`,
              backgroundColor: `${charColor}08`,
            }}
          >
            {reactionText}
            {isLoading && (
              <span className="inline-block w-1 h-3 ml-0.5 animate-pulse" style={{ backgroundColor: charColor }} />
            )}
          </div>

          {/* State 4: Action Footer */}
          {!isLoading && (
            <div className="flex items-center gap-1 px-2 py-1.5 border-t border-slate-800 bg-slate-900/50">
              <button
                onClick={() => onInsertToDraft(reactionText)}
                className="flex items-center gap-1 px-2 py-1 text-[10px] text-slate-400 hover:text-emerald-400 hover:bg-emerald-500/10 rounded transition-colors"
                title="Insert to Draft (Enter)"
              >
                <ArrowDown className="w-2.5 h-2.5" />
                Insert
                <kbd className="ml-1 px-1 py-0.5 bg-slate-800 rounded text-[8px]">Enter</kbd>
              </button>

              <button
                onClick={() => onMoveToSidebar(reactionText, selectedCharacter.id)}
                className="flex items-center gap-1 px-2 py-1 text-[10px] text-slate-400 hover:text-blue-400 hover:bg-blue-500/10 rounded transition-colors"
                title="Move to Sidebar (Tab)"
              >
                <ArrowRight className="w-2.5 h-2.5" />
                Sidebar
                <kbd className="ml-1 px-1 py-0.5 bg-slate-800 rounded text-[8px]">Tab</kbd>
              </button>

              <button
                onClick={onDismiss}
                className="flex items-center gap-1 px-2 py-1 text-[10px] text-slate-400 hover:text-red-400 hover:bg-red-500/10 rounded transition-colors ml-auto"
                title="Dismiss (Esc)"
              >
                <X className="w-2.5 h-2.5" />
                <kbd className="ml-1 px-1 py-0.5 bg-slate-800 rounded text-[8px]">Esc</kbd>
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
