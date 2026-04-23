"use client";

import { useEffect, useState } from "react";
import { useChronographStore } from "@/store/chronographStore";
import { EntityLane } from "./EntityLane";
import { OutlineCardRow, OutlineCard } from "./OutlineCard";
import { Button } from "@/components/ui/Button";
import { chronographAPI, entityProfilesAPI } from "@/lib/api";

interface ChronographProps {
  storyId: string;
}

export function Chronograph({ storyId }: ChronographProps) {
  const {
    viewMode,
    setViewMode,
    entityLanes,
    setEntityLanes,
    relationshipLanes,
    setRelationshipLanes,
    outlineCards,
    setOutlineCards,
    selectedCardId,
    setSelectedCardId,
    selectedEntityId,
    setSelectedEntityId,
    isLoading,
    setLoading,
    error,
    setError,
  } = useChronographStore();

  const [focusedEntity, setFocusedEntity] = useState<{
    name: string;
    arc_type: string;
    points: Array<{ position: number; emotion: string; color: string }>;
  } | null>(null);

  // Load chronograph data
  useEffect(() => {
    async function loadData() {
      setLoading(true);
      try {
        const data = await chronographAPI.getData(storyId) as {
          entities?: Array<{ id: string; entity_id: string; name: string; symbol: string; symbol_color: string }>;
          narrative_points?: Array<{ entity_id: string; story_position: number; emotional_point_id: string; valence: number; arousal: number; display_color: string }>;
          relationships?: Array<{ id: string; entity_a_id: string; entity_b_id: string; relationship_symbol: string; relationship_color: string }>;
          relationship_points?: Array<{ relationship_id: string; story_position: number; valence: number; intensity: number; display_color: string }>;
          outline_cards?: Array<unknown>;
        };

        // Process entity lanes
        const entities = data.entities || [];
        const narrativePoints = data.narrative_points || [];

        const lanes = entities.map((entity) => ({
          entity: {
            id: entity.id,
            entity_id: entity.entity_id,
            name: entity.name,
            symbol: entity.symbol,
            symbol_color: entity.symbol_color,
          },
          points: narrativePoints
            .filter((p) => p.entity_id === entity.entity_id)
            .map((p) => ({
              id: `${entity.entity_id}-${p.story_position}`,
              story_position: p.story_position,
              emotional_point_id: p.emotional_point_id,
              valence: p.valence,
              arousal: p.arousal,
              display_color: p.display_color,
            })),
        }));

        setEntityLanes(lanes);

        // Process relationship lanes
        const relationships = data.relationships || [];
        const relationshipPoints = data.relationship_points || [];

        const relLanes = relationships.map((rel) => ({
          relationship: {
            id: rel.id,
            entity_a_id: rel.entity_a_id,
            entity_b_id: rel.entity_b_id,
            relationship_symbol: rel.relationship_symbol,
            relationship_color: rel.relationship_color,
          },
          points: relationshipPoints
            .filter((p) => p.relationship_id === rel.id)
            .map((p) => ({
              id: `${rel.id}-${p.story_position}`,
              story_position: p.story_position,
              valence: p.valence,
              intensity: p.intensity,
              display_color: p.display_color,
            })),
        }));

        setRelationshipLanes(relLanes);

        // Set outline cards
        setOutlineCards((data.outline_cards || []) as typeof outlineCards);
        setError(null);
      } catch (err) {
        console.error("Failed to load chronograph data:", err);
        setError("Failed to load visualization data");
      } finally {
        setLoading(false);
      }
    }

    loadData();
  }, [storyId, setEntityLanes, setRelationshipLanes, setOutlineCards, setLoading, setError]);

  // Load entity focus data when selected
  useEffect(() => {
    async function loadEntityFocus() {
      if (!selectedEntityId) {
        setFocusedEntity(null);
        return;
      }

      try {
        const data = await chronographAPI.getEntityFocus(storyId, selectedEntityId) as {
          entity?: { name: string; arc_type: string };
          narrative_points?: Array<{ story_position: number; emotional_point_id: string; display_color: string }>;
        };
        setFocusedEntity({
          name: data.entity?.name || "Unknown",
          arc_type: data.entity?.arc_type || "Unknown",
          points: (data.narrative_points || []).map((p) => ({
            position: p.story_position,
            emotion: p.emotional_point_id,
            color: p.display_color,
          })),
        });
      } catch (err) {
        console.error("Failed to load entity focus:", err);
      }
    }

    if (viewMode === "entity_focus" && selectedEntityId) {
      loadEntityFocus();
    }
  }, [selectedEntityId, viewMode, storyId]);

  const selectedCard = outlineCards.find((c) => c.id === selectedCardId);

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

      {/* Loading/Error states */}
      {isLoading && (
        <div className="flex items-center justify-center p-8">
          <div className="text-[var(--muted)]">Loading visualization...</div>
        </div>
      )}

      {error && (
        <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-lg mb-4">
          <p className="text-red-400">{error}</p>
        </div>
      )}

      {/* Main content */}
      {!isLoading && (
        <div className="flex-1 overflow-auto">
          {viewMode === "timeline" && (
            <div className="space-y-4">
              {/* Entity lanes */}
              <div className="p-4 bg-[var(--card)] rounded-lg">
                <h3 className="text-sm font-medium mb-3 text-[var(--muted)]">
                  Entity Lanes ({entityLanes.length})
                </h3>
                {entityLanes.length === 0 ? (
                  <p className="text-sm text-[var(--muted)]">
                    No entities tracked yet. Add entity profiles to see their narrative arcs.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {entityLanes.map((lane) => (
                      <EntityLane
                        key={lane.entity.id}
                        entity={lane.entity}
                        points={lane.points}
                        width={800}
                        onPointClick={() => {
                          setSelectedEntityId(lane.entity.entity_id);
                          setViewMode("entity_focus");
                        }}
                      />
                    ))}
                  </div>
                )}
              </div>

              {/* Relationship lanes */}
              {relationshipLanes.length > 0 && (
                <div className="p-4 bg-[var(--card)] rounded-lg">
                  <h3 className="text-sm font-medium mb-3 text-[var(--muted)]">
                    Relationship Lines ({relationshipLanes.length})
                  </h3>
                  {relationshipLanes.map((lane) => (
                    <div
                      key={lane.relationship.id}
                      className="flex items-center gap-4 py-2 hover:bg-[var(--background)] rounded px-2 cursor-pointer"
                    >
                      <span
                        className="glyph text-lg"
                        style={{ color: lane.relationship.relationship_color }}
                      >
                        {lane.relationship.relationship_symbol}
                      </span>
                      <span className="text-sm">
                        {lane.relationship.entity_a_id} ⇄{" "}
                        {lane.relationship.entity_b_id}
                      </span>
                      <span className="text-xs text-[var(--muted)]">
                        {lane.points.length} points
                      </span>
                    </div>
                  ))}
                </div>
              )}

              {/* Outline cards */}
              <div className="p-4 bg-[var(--card)] rounded-lg">
                <h3 className="text-sm font-medium mb-3 text-[var(--muted)]">
                  Outline Cards ({outlineCards.length})
                </h3>
                {outlineCards.length === 0 ? (
                  <p className="text-sm text-[var(--muted)]">
                    No outline cards yet. Generate an outline to see cards.
                  </p>
                ) : (
                  <OutlineCardRow
                    cards={outlineCards}
                    selectedCardId={selectedCardId}
                    onCardClick={(card) => setSelectedCardId(card.id)}
                  />
                )}
              </div>
            </div>
          )}

          {viewMode === "entity_focus" && (
            <div className="space-y-4">
              {/* Entity selector */}
              <div className="p-4 bg-[var(--card)] rounded-lg">
                <h3 className="text-sm font-medium mb-3 text-[var(--muted)]">
                  Select Entity
                </h3>
                <div className="flex flex-wrap gap-2">
                  {entityLanes.map((lane) => (
                    <button
                      key={lane.entity.id}
                      className={`px-3 py-1.5 rounded-lg text-sm flex items-center gap-2 transition-colors ${
                        selectedEntityId === lane.entity.entity_id
                          ? "bg-[var(--primary)] text-white"
                          : "bg-[var(--background)] hover:bg-[var(--muted)]/20"
                      }`}
                      onClick={() => setSelectedEntityId(lane.entity.entity_id)}
                    >
                      <span
                        className="glyph"
                        style={{ color: lane.entity.symbol_color }}
                      >
                        {lane.entity.symbol}
                      </span>
                      {lane.entity.name}
                    </button>
                  ))}
                </div>
              </div>

              {/* Entity arc visualization */}
              {focusedEntity && (
                <div className="p-4 bg-[var(--card)] rounded-lg">
                  <div className="flex items-center justify-between mb-4">
                    <div>
                      <h3 className="text-lg font-medium">{focusedEntity.name}</h3>
                      <p className="text-sm text-[var(--muted)]">
                        Arc: {focusedEntity.arc_type}
                      </p>
                    </div>
                    <span className="text-sm text-[var(--muted)]">
                      {focusedEntity.points.length} narrative points
                    </span>
                  </div>

                  {/* Arc visualization */}
                  <div className="relative h-32 bg-[var(--background)] rounded-lg overflow-hidden">
                    <svg className="w-full h-full" viewBox="0 0 100 100" preserveAspectRatio="none">
                      {focusedEntity.points.length > 1 && (
                        <path
                          d={generateArcPath(focusedEntity.points)}
                          fill="none"
                          stroke="var(--primary)"
                          strokeWidth="2"
                          strokeOpacity="0.5"
                        />
                      )}
                    </svg>
                    {focusedEntity.points.map((point, i) => (
                      <div
                        key={i}
                        className="absolute w-4 h-4 rounded-full border-2 border-white transform -translate-x-1/2 -translate-y-1/2 cursor-pointer hover:scale-125 transition-transform"
                        style={{
                          left: `${point.position * 100}%`,
                          top: "50%",
                          backgroundColor: point.color,
                        }}
                        title={point.emotion}
                      />
                    ))}
                  </div>

                  {/* Point details */}
                  <div className="mt-4 grid grid-cols-2 md:grid-cols-4 gap-2">
                    {focusedEntity.points.map((point, i) => (
                      <div
                        key={i}
                        className="p-2 bg-[var(--background)] rounded text-xs"
                        style={{ borderLeft: `3px solid ${point.color}` }}
                      >
                        <div className="font-medium">{(point.position * 100).toFixed(0)}%</div>
                        <div className="text-[var(--muted)]">{point.emotion}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {!focusedEntity && selectedEntityId && (
                <div className="p-4 bg-[var(--card)] rounded-lg text-center">
                  <p className="text-[var(--muted)]">Loading entity data...</p>
                </div>
              )}

              {!selectedEntityId && (
                <div className="p-4 bg-[var(--card)] rounded-lg text-center">
                  <p className="text-[var(--muted)]">
                    Select an entity above to view their complete narrative arc
                  </p>
                </div>
              )}
            </div>
          )}

          {viewMode === "graph" && (
            <div className="p-4 bg-[var(--card)] rounded-lg">
              <h3 className="text-lg font-medium mb-4">Relationship Graph</h3>
              <div className="h-96 bg-[var(--background)] rounded-lg flex items-center justify-center">
                <div className="text-center">
                  <p className="text-[var(--muted)] mb-2">
                    D3.js network visualization
                  </p>
                  <p className="text-xs text-[var(--muted)]">
                    {entityLanes.length} entities, {relationshipLanes.length} relationships
                  </p>
                </div>
              </div>
            </div>
          )}

          {viewMode === "card_editor" && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {/* Card list */}
              <div className="p-4 bg-[var(--card)] rounded-lg">
                <h3 className="text-sm font-medium mb-3 text-[var(--muted)]">
                  Select Card to Edit
                </h3>
                <div className="space-y-2 max-h-[500px] overflow-y-auto">
                  {outlineCards.map((card) => (
                    <div
                      key={card.id}
                      className={`p-3 rounded-lg cursor-pointer transition-colors ${
                        selectedCardId === card.id
                          ? "bg-[var(--primary)]/20 border border-[var(--primary)]"
                          : "bg-[var(--background)] hover:bg-[var(--muted)]/10"
                      }`}
                      onClick={() => setSelectedCardId(card.id)}
                    >
                      <div className="flex items-center gap-2">
                        <span
                          className="w-2 h-2 rounded-full"
                          style={{ backgroundColor: card.primary_color }}
                        />
                        <span className="text-sm font-medium">
                          {card.act}.{card.scene_number}
                        </span>
                        <span className="text-sm">{card.title}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Card editor */}
              <div className="p-4 bg-[var(--card)] rounded-lg">
                {selectedCard ? (
                  <div>
                    <h3 className="text-lg font-medium mb-4">{selectedCard.title}</h3>
                    <div className="space-y-4">
                      <div>
                        <label className="text-xs text-[var(--muted)]">Summary</label>
                        <p className="text-sm mt-1">{selectedCard.summary}</p>
                      </div>
                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <label className="text-xs text-[var(--muted)]">Stakes</label>
                          <div className="flex items-center gap-2 mt-1">
                            <div
                              className="w-3 h-3 rounded-full"
                              style={{ backgroundColor: selectedCard.stakes_color }}
                            />
                            <span className="text-sm">
                              {(selectedCard.stakes_level * 100).toFixed(0)}%
                            </span>
                          </div>
                        </div>
                        <div>
                          <label className="text-xs text-[var(--muted)]">Position</label>
                          <p className="text-sm mt-1">
                            {(selectedCard.story_position * 100).toFixed(0)}%
                          </p>
                        </div>
                      </div>
                      {selectedCard.entity_symbols.length > 0 && (
                        <div>
                          <label className="text-xs text-[var(--muted)]">Entities</label>
                          <div className="flex gap-2 mt-1">
                            {selectedCard.entity_symbols.map((symbol, i) => (
                              <span key={i} className="glyph text-lg">
                                {symbol}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                ) : (
                  <div className="text-center py-8">
                    <p className="text-[var(--muted)]">
                      Select a card to view and edit details
                    </p>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function generateArcPath(
  points: Array<{ position: number; color: string }>
): string {
  if (points.length < 2) return "";

  const width = 100;
  const height = 100;
  const padding = 10;

  const sortedPoints = [...points].sort((a, b) => a.position - b.position);

  const pathPoints = sortedPoints.map((p, i) => ({
    x: padding + p.position * (width - 2 * padding),
    y: height / 2 + Math.sin((i / sortedPoints.length) * Math.PI * 2) * 20,
  }));

  let path = `M ${pathPoints[0].x} ${pathPoints[0].y}`;

  for (let i = 1; i < pathPoints.length; i++) {
    const prev = pathPoints[i - 1];
    const curr = pathPoints[i];
    const cpX = (prev.x + curr.x) / 2;
    path += ` Q ${cpX} ${prev.y} ${curr.x} ${curr.y}`;
  }

  return path;
}

