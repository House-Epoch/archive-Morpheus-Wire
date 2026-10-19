import { createBrowserClient } from "@supabase/ssr";

export function createClient() {
  return createBrowserClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!
  );
}

// Types for Morpheus Script tables
export interface Story {
  id: string;
  user_id: string;
  title: string;
  prompt: string | null;
  genre: string | null;
  length_tier: string | null;
  status: "draft" | "outlining" | "writing" | "completed" | "archived";
  world_config: Record<string, unknown> | null;
  active_entities: string[] | null;
  created_at: string;
  updated_at: string;
}

export interface Pitch {
  id: string;
  user_id: string;
  title: string;
  prompt: string;
  genre: string | null;
  source_program: string | null;
  source_color: string | null;
  created_at: string;
}

export interface Act {
  id: string;
  story_id: string;
  act_number: number;
  version: number;
  content: Record<string, unknown>;
  status: "pending" | "approved" | "rejected";
  user_guidance: string | null;
  operator_mode: "add_context" | "restrict_context" | "neutral" | null;
  created_at: string;
  is_current: boolean;
}

export interface Scene {
  id: string;
  act_id: string;
  scene_number: number;
  location_tag: string | null;
  time_tag: string | null;
  time_of_day: string | null;
  pov_character: string | null;
  characters: string[] | null;
  entities_present: string[] | null;
  beats: string[] | null;
  purpose: string | null;
  context_vectors: Record<string, unknown> | null;
  conflict_flags: Array<{
    type: string;
    description: string;
    severity: string;
    resolved: boolean;
  }> | null;
  target_emotional_point: string | null;
  target_stakes: number | null;
  prose: string | null;
  prose_text: string | null;
  word_count: number;
  status: "pending" | "writing" | "complete" | "flagged";
  auto_accepted: boolean;
  created_at: string;
}

export interface EntityProfile {
  id: string;
  story_id: string;
  entity_id: string;
  entity_type: string;
  name: string;
  symbol: string;
  symbol_color: string;
  arc_type: string;
  arc_template: Record<string, unknown>;
  current_emotional_point: string | null;
  current_stakes: number;
  current_arc_position: number;
  created_at: string;
  updated_at: string;
}

export interface RelationshipLine {
  id: string;
  story_id: string;
  entity_a_id: string;
  entity_b_id: string;
  relationship_symbol: string;
  relationship_color: string;
  relationship_type: string;
  current_valence: number;
  current_intensity: number;
  current_power_balance: number;
  created_at: string;
  updated_at: string;
}

export interface OutlineCard {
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
}

