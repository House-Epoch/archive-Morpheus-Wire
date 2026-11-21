"use client";

import { useEffect } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { Chronograph } from "@/components/chronograph/Chronograph";
import { useChronographStore } from "@/store/chronographStore";
import { chronographAPI } from "@/lib/api";

export default function ChronographPage() {
  const params = useParams();
  const storyId = params.id as string;
  
  const {
    setEntityLanes,
    setRelationshipLanes,
    setOutlineCards,
    setLoading,
    setError,
    reset,
  } = useChronographStore();
  
  useEffect(() => {
    async function loadChronographData() {
      setLoading(true);
      try {
        const data = await chronographAPI.getData(storyId) as {
          entity_lanes: Array<{
            entity: {
              id: string;
              entity_id: string;
              name: string;
              symbol: string;
              symbol_color: string;
            };
            points: Array<{
              id: string;
              story_position: number;
              emotional_point_id: string;
              valence: number;
              arousal: number;
              display_color: string;
            }>;
          }>;
          relationship_lanes: Array<{
            relationship: {
              id: string;
              entity_a_id: string;
              entity_b_id: string;
              relationship_symbol: string;
              relationship_color: string;
            };
            points: Array<{
              id: string;
              story_position: number;
              valence: number;
              intensity: number;
              display_color: string;
            }>;
          }>;
          outline_cards: Array<{
            id: string;
            story_id: string;
            scene_id: string;
            act: number;
            scene_number: number;
            story_position: number;
            title: string;
            summary: string;
            primary_color: string;
            color_vector_valence: number;
            color_vector_arousal: number;
            color_gradient: string[];
            stakes_level: number;
            stakes_color: string;
            entity_symbols: string[];
            active_relationships: string[];
            inbound_connections: string[];
            outbound_connections: string[];
            user_modifications: Record<string, unknown>;
            created_at: string;
            updated_at: string;
          }>;
        };
        setEntityLanes(data.entity_lanes || []);
        setRelationshipLanes(data.relationship_lanes || []);
        setOutlineCards(data.outline_cards || []);
      } catch (error) {
        console.error("Failed to load chronograph data:", error);
        setError("Failed to load chronograph data");
      } finally {
        setLoading(false);
      }
    }
    
    loadChronographData();
    
    return () => {
      reset();
    };
  }, [storyId, setEntityLanes, setRelationshipLanes, setOutlineCards, setLoading, setError, reset]);
  
  return (
    <div className="min-h-screen p-8">
      <div className="max-w-7xl mx-auto">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div>
            <Link
              href={`/stories/${storyId}`}
              className="text-sm text-[var(--muted)] hover:text-[var(--foreground)] mb-2 inline-block"
            >
              ← Back to Story
            </Link>
            <h1 className="text-2xl font-bold">Chronograph</h1>
            <p className="text-[var(--muted)]">Visual story manipulation interface</p>
          </div>
          <div className="flex gap-2">
            <Button
              variant="secondary"
              onClick={() => chronographAPI.export(storyId)}
            >
              Export
            </Button>
          </div>
        </div>
        
        {/* Chronograph component */}
        <div className="h-[calc(100vh-200px)]">
          <Chronograph storyId={storyId} />
        </div>
      </div>
    </div>
  );
}

