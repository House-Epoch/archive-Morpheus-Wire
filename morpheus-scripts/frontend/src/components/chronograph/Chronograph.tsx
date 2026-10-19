"use client";

import { useChronographStore } from "@/store/chronographStore";
import { EntityLane } from "./EntityLane";
import { OutlineCardRow } from "./OutlineCard";
import { Button } from "@/components/ui/Button";

interface ChronographProps {
  storyId: string;
}

export function Chronograph({ storyId }: ChronographProps) {
  const {
    viewMode,
    setViewMode,
    entityLanes,
    relationshipLanes,
    outlineCards,
    selectedCardId,
    setSelectedCardId,
    selectedEntityId,
    setSelectedEntityId,
  } = useChronographStore();
  
  return (
    <div className="flex flex-col h-full">
      {/* View mode selector */}
      <div className="flex gap-2 mb-4 p-2 bg-[var(--card)] rounded-lg">
        <Button
          size="sm"
          variant={viewMode === "timeline" ? "primary" : "ghost"}
          onClick={() => setViewMode("timeline")}
        >
          Timeline
        </Button>
        <Button
          size="sm"
          variant={viewMode === "entity_focus" ? "primary" : "ghost"}
          onClick={() => setViewMode("entity_focus")}
        >
          Entity Focus
        </Button>
        <Button
          size="sm"
          variant={viewMode === "graph" ? "primary" : "ghost"}
          onClick={() => setViewMode("graph")}
        >
          Graph
        </Button>
        <Button
          size="sm"
          variant={viewMode === "card_editor" ? "primary" : "ghost"}
          onClick={() => setViewMode("card_editor")}
        >
          Card Editor
        </Button>
      </div>
      
      {/* Main content */}
      <div className="flex-1 overflow-auto">
        {viewMode === "timeline" && (
          <div className="space-y-4">
            {/* Entity lanes */}
            <div className="p-4 bg-[var(--card)] rounded-lg">
              <h3 className="text-sm font-medium mb-3 text-[var(--muted)]">
                Entity Lanes
              </h3>
              {entityLanes.length === 0 ? (
                <p className="text-sm text-[var(--muted)]">
                  No entities tracked yet
                </p>
              ) : (
                entityLanes.map((lane) => (
                  <EntityLane
                    key={lane.entity.id}
                    entity={lane.entity}
                    points={lane.points}
                    width={800}
                    onPointClick={(point) => {
                      setSelectedEntityId(lane.entity.entity_id);
                    }}
                  />
                ))
              )}
            </div>
            
            {/* Relationship lanes */}
            {relationshipLanes.length > 0 && (
              <div className="p-4 bg-[var(--card)] rounded-lg">
                <h3 className="text-sm font-medium mb-3 text-[var(--muted)]">
                  Relationship Lines
                </h3>
                {relationshipLanes.map((lane) => (
                  <div
                    key={lane.relationship.id}
                    className="flex items-center gap-4 py-2"
                  >
                    <span
                      className="glyph text-lg"
                      style={{ color: lane.relationship.relationship_color }}
                    >
                      {lane.relationship.relationship_symbol}
                    </span>
                    <span className="text-sm text-[var(--muted)]">
                      {lane.relationship.entity_a_id} ⇄{" "}
                      {lane.relationship.entity_b_id}
                    </span>
                  </div>
                ))}
              </div>
            )}
            
            {/* Outline cards */}
            <div className="p-4 bg-[var(--card)] rounded-lg">
              <h3 className="text-sm font-medium mb-3 text-[var(--muted)]">
                Outline Cards
              </h3>
              <OutlineCardRow
                cards={outlineCards}
                selectedCardId={selectedCardId}
                onCardClick={(card) => setSelectedCardId(card.id)}
              />
            </div>
          </div>
        )}
        
        {viewMode === "entity_focus" && (
          <div className="p-4 bg-[var(--card)] rounded-lg">
            <h3 className="text-lg font-medium mb-4">Entity Focus View</h3>
            <p className="text-[var(--muted)]">
              Select an entity to view their complete narrative arc
            </p>
          </div>
        )}
        
        {viewMode === "graph" && (
          <div className="p-4 bg-[var(--card)] rounded-lg">
            <h3 className="text-lg font-medium mb-4">Relationship Graph</h3>
            <p className="text-[var(--muted)]">
              D3.js network visualization coming soon
            </p>
          </div>
        )}
        
        {viewMode === "card_editor" && (
          <div className="p-4 bg-[var(--card)] rounded-lg">
            <h3 className="text-lg font-medium mb-4">Card Editor</h3>
            <p className="text-[var(--muted)]">
              Select a card to edit with inference preview
            </p>
          </div>
        )}
      </div>
    </div>
  );
}

