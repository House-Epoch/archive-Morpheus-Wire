// Entity Types
export type EntityType = 'character' | 'location' | 'prop';

export interface CharacterAttributes {
  hair_color?: string;
  hair_style?: string;
  eye_color?: string;
  skin_tone?: string;
  costume_description?: string;
  accessories?: string[];
  distinguishing_features?: string[];
  age_appearance?: string;
  build?: string;
}

export interface LocationAttributes {
  lighting?: string;
  color_palette?: string[];
  key_elements?: string[];
  atmosphere?: string;
  time_of_day?: string;
}

export interface PropAttributes {
  material?: string;
  color?: string;
  size?: string;
  distinctive_features?: string[];
}

export interface ReferenceSheet {
  id: string;
  entity_id: string;
  entity_type: EntityType;
  display_name: string;
  file_path: string;
  file_url?: string;
  attributes: CharacterAttributes | LocationAttributes | PropAttributes;
  created_at: string;
}

export interface Production {
  id: string;
  name: string;
  description?: string;
  folder_path?: string;
  script_path?: string;
  script_content?: string;
  frames_path?: string;
  references_path?: string;
  frame_count?: number;
  reference_count?: number;
  status?: string;
  created_at: string;
  updated_at: string;
}

// Alias for clarity
export type Project = Production;

export interface Frame {
  id: string;
  production_id: string;
  scene_number: number;
  frame_number: number;
  file_path: string;
  file_url?: string;
  status: 'pending' | 'analyzing' | 'needs_edit' | 'editing' | 'verified' | 'approved';
  entities_detected: string[];
  created_at: string;
}

export interface Scene {
  scene_number: number;
  title: string;
  location_id?: string;
  description: string;
  characters: string[];
  props: string[];
}

// Analysis Types
export type DiscrepancyType = 'character' | 'position' | 'environment' | 'props';
export type SeverityLevel = 'critical' | 'high' | 'medium' | 'low';

export interface Discrepancy {
  id?: string;
  frame_id: string;
  entity_id: string;
  discrepancy_type: DiscrepancyType;
  severity: SeverityLevel;
  description: string;
  expected_value?: string;
  actual_value?: string;
  source: 'reference' | 'neighbor' | 'script';
  confidence: number;
}

export interface FrameAnalysis {
  id: string;
  frame_id: string;
  production_id: string;
  window_frames: string[];
  discrepancies: Discrepancy[];
  status: 'pending' | 'in_progress' | 'completed' | 'failed';
  created_at: string;
  completed_at?: string;
}

export interface AnalysisProgress {
  production_id: string;
  total_frames: number;
  completed_frames: number;
  current_frame_id?: string;
  status: 'queued' | 'in_progress' | 'completed' | 'failed';
  error_message?: string;
}

// Edit Types
export interface EditInstruction {
  category: 'character' | 'position' | 'environment' | 'props';
  entity_id: string;
  attribute: string;
  current_value: string;
  target_value: string;
  arrow_notation: string;
  priority: number;
}

export interface EditPrompt {
  id: string;
  frame_id: string;
  analysis_id: string;
  instructions: EditInstruction[];
  full_prompt: string;
  json_payload: Record<string, unknown>;
  status: 'pending' | 'executing' | 'completed' | 'failed' | 'verified';
  created_at: string;
}

export interface EditResult {
  id: string;
  prompt_id: string;
  frame_id: string;
  original_file_path: string;
  edited_file_path?: string;
  execution_time_ms?: number;
  status: 'pending' | 'success' | 'failed' | 'needs_retry';
  verification_status?: 'pending' | 'passed' | 'failed';
  error_message?: string;
}

