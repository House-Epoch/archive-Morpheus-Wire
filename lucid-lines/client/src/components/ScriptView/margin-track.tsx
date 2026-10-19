/**
 * ASK ACTOR MARGIN TRACK
 *
 * A dedicated vertical column on the right edge of Script View for
 * Ask Actor inline reactions. Similar to Google Docs comment anchors.
 *
 * Each reaction card is visually connected to its source text via a
 * thin anchor line from the highlighted prose to the margin card.
 *
 * STACKING: Multiple reactions stack vertically, ordered top-to-bottom
 * matching the document order of their source highlights.
 *
 * CARD LIFECYCLE:
 * - While generating: pulsing skeleton with "[Character] thinking..."
 * - Streamed result: styled distinctly (smaller font, tinted background)
 * - Footer actions:
 *   [Insert (Enter)] — insert reaction to draft at cursor
 *   [To Sidebar (Tab)] — move to Morpheus sidebar chat
 *   [Dismiss (Esc)] — fade out, remaining cards reflow
 *
 * NON-MODAL: The margin track never blocks typing. The cursor stays
 * in the document. LLM streaming happens asynchronously.
 */

import React, { useState, useCallback } from 'react';
import {
  MessageCircle,
  ArrowDownToLine,
  PanelRightOpen,
  X,
  Loader2,
} from 'lucide-react';

// ============================================================
// TYPES
// ============================================================

export interface MarginCard {
  id: string;
  /** Character entity ID */
  characterId: string;
  /** Character display name */
  characterName: string;
  /** Character state modifiers (outfit, mood, etc.) */
  stateModifiers?: string[];
  /** The source prose text this reaction is anchored to */
  sourceText: string;
  /** Document position of the source highlight */
  sourceFrom: number;
  sourceTo: number;
  /** The character's reaction text (streams in) */
  reactionText: string;
  /** Whether the reaction is still being generated */
  isStreaming: boolean;
  /** Whether the card has been dismissed */
  isDismissed: boolean;
  /** Avatar URL or initial */
  avatarUrl?: string;
}

interface MarginTrackProps {
  /** Active margin cards */
  cards: MarginCard[];
  /** Insert reaction text at cursor position */
  onInsert: (cardId: string, text: string) => void;
  /** Move reaction to Morpheus sidebar chat */
  onMoveToSidebar: (cardId: string) => void;
  /** Dismiss a card */
  onDismiss: (cardId: string) => void;
  /** Whether Zen Mode is active (hides track) */
  zenMode?: boolean;
}

// ============================================================
// COMPONENT
// ============================================================

export default function MarginTrack({
  cards,
  onInsert,
  onMoveToSidebar,
  onDismiss,
  zenMode = false,
}: MarginTrackProps) {
  if (zenMode) return null;

  // Filter out dismissed cards and sort by source position
  const visibleCards = cards
    .filter(c => !c.isDismissed)
    .sort((a, b) => a.sourceFrom - b.sourceFrom);

  if (visibleCards.length === 0) return null;

  return (
    <div className="w-[240px] shrink-0 border-l border-[#1a1a1a] overflow-y-auto">
      <div className="p-2 space-y-2">
        {visibleCards.map((card) => (
          <MarginReactionCard
            key={card.id}
            card={card}
            onInsert={onInsert}
            onMoveToSidebar={onMoveToSidebar}
            onDismiss={onDismiss}
          />
        ))}
      </div>
    </div>
  );
}

// ============================================================
// REACTION CARD
// ============================================================

function MarginReactionCard({
  card,
  onInsert,
  onMoveToSidebar,
  onDismiss,
}: {
  card: MarginCard;
  onInsert: (cardId: string, text: string) => void;
  onMoveToSidebar: (cardId: string) => void;
  onDismiss: (cardId: string) => void;
}) {
  const [isHovered, setIsHovered] = useState(false);

  return (
    <div
      className={`relative rounded-lg border transition-all duration-200 ${
        card.isStreaming
          ? 'border-purple-500/30 bg-purple-500/5'
          : 'border-[#2a2a2a] bg-[#111]'
      }`}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
    >
      {/* Anchor line indicator (left edge) */}
      <div
        className="absolute left-0 top-3 bottom-3 w-0.5 rounded-full"
        style={{ backgroundColor: 'rgba(168, 85, 247, 0.3)' }}
      />

      {/* Header */}
      <div className="flex items-center gap-1.5 px-3 pt-2 pb-1">
        {/* Avatar */}
        <div className="w-5 h-5 rounded-full bg-purple-500/20 flex items-center justify-center shrink-0">
          {card.avatarUrl ? (
            <img src={card.avatarUrl} className="w-5 h-5 rounded-full" alt="" />
          ) : (
            <span className="text-[9px] text-purple-400 font-bold">
              {card.characterName.charAt(0).toUpperCase()}
            </span>
          )}
        </div>

        {/* Character name + state */}
        <div className="flex-1 min-w-0">
          <span className="text-[10px] font-medium text-purple-400 truncate block">
            {card.characterName}
          </span>
          {card.stateModifiers && card.stateModifiers.length > 0 && (
            <span className="text-[8px] text-gray-600 truncate block">
              {card.stateModifiers.join(' · ')}
            </span>
          )}
        </div>

        {/* Dismiss button */}
        <button
          onClick={() => onDismiss(card.id)}
          className="p-0.5 rounded text-gray-600 hover:text-gray-400 transition-colors shrink-0"
          title="Dismiss (Esc)"
        >
          <X className="w-3 h-3" />
        </button>
      </div>

      {/* Source context (abbreviated) */}
      <div className="px-3 pb-1">
        <p className="text-[9px] text-gray-600 italic truncate">
          re: &ldquo;{card.sourceText.slice(0, 60)}{card.sourceText.length > 60 ? '…' : ''}&rdquo;
        </p>
      </div>

      {/* Reaction content */}
      <div className="px-3 pb-2">
        {card.isStreaming ? (
          <div className="flex items-center gap-1.5">
            <Loader2 className="w-3 h-3 text-purple-400 animate-spin" />
            <span className="text-[10px] text-purple-400/60">
              {card.characterName} thinking…
            </span>
          </div>
        ) : (
          <p className="text-[11px] text-gray-300 leading-relaxed whitespace-pre-wrap">
            {card.reactionText}
          </p>
        )}
      </div>

      {/* Action footer */}
      {!card.isStreaming && card.reactionText && (
        <div className={`flex items-center gap-0.5 px-2 py-1 border-t border-[#1a1a1a] transition-opacity ${
          isHovered ? 'opacity-100' : 'opacity-0'
        }`}>
          <button
            onClick={() => onInsert(card.id, card.reactionText)}
            className="flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] text-green-500 hover:bg-green-500/10 transition-colors"
            title="Insert to Draft (Enter)"
          >
            <ArrowDownToLine className="w-2.5 h-2.5" />
            Insert
          </button>

          <button
            onClick={() => onMoveToSidebar(card.id)}
            className="flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] text-blue-400 hover:bg-blue-500/10 transition-colors"
            title="To Sidebar (Tab)"
          >
            <PanelRightOpen className="w-2.5 h-2.5" />
            Sidebar
          </button>

          <button
            onClick={() => onDismiss(card.id)}
            className="flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] text-gray-500 hover:bg-gray-500/10 transition-colors ml-auto"
            title="Dismiss (Esc)"
          >
            <X className="w-2.5 h-2.5" />
          </button>
        </div>
      )}

      {/* Keyboard shortcut hints (shown on hover) */}
      {isHovered && !card.isStreaming && card.reactionText && (
        <div className="px-2 pb-1 flex gap-2 text-[8px] text-gray-600">
          <span><kbd className="px-0.5 bg-[#1a1a1a] rounded text-[7px]">↵</kbd> Insert</span>
          <span><kbd className="px-0.5 bg-[#1a1a1a] rounded text-[7px]">⇥</kbd> Sidebar</span>
          <span><kbd className="px-0.5 bg-[#1a1a1a] rounded text-[7px]">Esc</kbd> Dismiss</span>
        </div>
      )}
    </div>
  );
}
