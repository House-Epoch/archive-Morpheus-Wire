"use client";

import type { OutlineCard as OutlineCardType } from "@/lib/supabase";

interface OutlineCardProps {
  card: OutlineCardType;
  isSelected?: boolean;
  onClick?: () => void;
}

export function OutlineCard({ card, isSelected, onClick }: OutlineCardProps) {
  return (
    <div
      className={`
        outline-card min-w-[120px] max-w-[160px]
        ${isSelected ? "border-[var(--primary)] ring-2 ring-[var(--primary)]30" : ""}
      `}
      style={{
        borderLeftColor: card.primary_color,
        borderLeftWidth: "4px",
      }}
      onClick={onClick}
    >
      {/* Header */}
      <div className="flex items-center justify-between mb-2">
        <span className="text-xs text-[var(--muted)]">
          {card.act}.{card.scene_number}
        </span>
        <div
          className="w-3 h-3 rounded-full"
          style={{ backgroundColor: card.stakes_color }}
          title={`Stakes: ${(card.stakes_level * 100).toFixed(0)}%`}
        />
      </div>
      
      {/* Title */}
      <h4 className="text-sm font-medium mb-2 line-clamp-2">{card.title}</h4>
      
      {/* Entity symbols */}
      {card.entity_symbols.length > 0 && (
        <div className="flex gap-1 mb-2">
          {card.entity_symbols.slice(0, 4).map((symbol, i) => (
            <span key={i} className="glyph text-sm">
              {symbol}
            </span>
          ))}
          {card.entity_symbols.length > 4 && (
            <span className="text-xs text-[var(--muted)]">
              +{card.entity_symbols.length - 4}
            </span>
          )}
        </div>
      )}
      
      {/* Color gradient bar */}
      {card.color_gradient.length > 0 && (
        <div className="h-1 rounded-full overflow-hidden flex">
          {card.color_gradient.map((color, i) => (
            <div
              key={i}
              className="flex-1"
              style={{ backgroundColor: color }}
            />
          ))}
        </div>
      )}
      
      {/* Modification indicator */}
      {Object.keys(card.user_modifications).length > 0 && (
        <div className="mt-2 text-xs text-[var(--accent)]">
          ✎ Modified
        </div>
      )}
    </div>
  );
}

interface OutlineCardRowProps {
  cards: OutlineCardType[];
  selectedCardId?: string | null;
  onCardClick?: (card: OutlineCardType) => void;
}

export function OutlineCardRow({
  cards,
  selectedCardId,
  onCardClick,
}: OutlineCardRowProps) {
  const sortedCards = [...cards].sort(
    (a, b) => a.story_position - b.story_position
  );
  
  // Group by act
  const actGroups = sortedCards.reduce((acc, card) => {
    if (!acc[card.act]) acc[card.act] = [];
    acc[card.act].push(card);
    return acc;
  }, {} as Record<number, OutlineCardType[]>);
  
  return (
    <div className="flex gap-6 overflow-x-auto pb-4">
      {Object.entries(actGroups).map(([act, actCards]) => (
        <div key={act} className="flex flex-col gap-2">
          <div className="text-xs text-[var(--muted)] font-medium">
            Act {act}
          </div>
          <div className="flex gap-2">
            {actCards.map((card) => (
              <OutlineCard
                key={card.id}
                card={card}
                isSelected={selectedCardId === card.id}
                onClick={() => onCardClick?.(card)}
              />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

