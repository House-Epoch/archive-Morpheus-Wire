/**
 * Lucidboard type definitions for Sprint 3.
 */

// Format configuration
export type LayerType = "IMAGE" | "VIDEO" | "DIALOGUE" | "SOUND";

export interface FormatConfig {
  format: "storyboard" | "comic" | "video";
  layers: LayerType[];
  aspectRatio: "16:9" | "3:4";
  cardLabel: string;
  groupLabel: string;
}

export const FORMAT_CONFIGS: Record<string, FormatConfig> = {
  storyboard: {
    format: "storyboard",
    layers: ["IMAGE", "DIALOGUE"],
    aspectRatio: "16:9",
    cardLabel: "Frame",
    groupLabel: "Scene",
  },
  comic: {
    format: "comic",
    layers: ["IMAGE", "DIALOGUE"],
    aspectRatio: "3:4",
    cardLabel: "Panel",
    groupLabel: "Page",
  },
  video: {
    format: "video",
    layers: ["IMAGE", "VIDEO", "DIALOGUE", "SOUND"],
    aspectRatio: "16:9",
    cardLabel: "Frame",
    groupLabel: "Scene",
  },
};

// Dialogue voice entry — per-speaker per-frame
export interface DialogueVoice {
  speaker: string;
  presence: "on_screen" | "off_screen";
  line: string;
  tagged: string;
  voice_description: string;
  psychology: string;
  voice_settings: Record<string, number>;
}

// Enriched dialogue prompt for a frame
export interface DialoguePrompt {
  character: string;
  line: string;
  tagged: string;
  emotion: string;
  voice_settings: Record<string, number>;
  voices: DialogueVoice[];
}

// Normalized timeline card
export interface TimelineCard {
  id: string;
  itemPath: string;
  label: string;
  groupLabel: string;
  groupNumber: number;
  imagePrompt: string;
  imageUrl: string | null;
  generatedAt: string | null;
  modelUsed: string | null;
  aspectRatio: "16:9" | "3:4";
  camera: string;
  characters: string[];
  props?: string[];
  location: string;
  caption?: string;
  beat?: string;
  notes?: string;
  dialogue?: string;
  videoPrompt?: string;
  dialoguePrompt?: DialoguePrompt | string | Record<string, unknown>;
  soundPrompt?: string;
  duration?: string;
  trimIn?: number;   // seconds trimmed from start — video starts at this offset
  trimOut?: number;  // seconds trimmed from end
  videoDurationSec?: number;  // natural duration of the generated video file
  videoUrl?: string | null;
}

// Generation state
export type CardGenState = "idle" | "generating" | "complete" | "error";

export interface CardGenStatus {
  state: CardGenState;
  error?: string;
  generationTimeMs?: number;

}

// API response types
export interface StagedPromptsResponse {
  run_id: string;
  format: "storyboard" | "comic" | "video";
  package: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface GenerateFrameResponse {
  success: boolean;
  image_url?: string;
  generation_time_ms?: number;
  model_used?: string;
  error?: string;
}

export interface UpdatePromptResponse {
  success: boolean;
  updated_path: string;
}

// Raw package types
export interface RawStoryboardFrame {
  frame_number: number;
  scene: number;
  image_prompt: string;
  caption?: string;
  camera: string;
  characters: string[];
  props?: string[];
  location: string;
  notes?: string;
  beat?: string;
  dialogue?: string;
  image_url?: string;
  generated_at?: string;
  model_used?: string;
}

export interface RawComicPanel {
  panel_number: number;
  beat?: string;
  image_prompt: string;
  dialogue?: string;
  camera: string;
  characters: string[];
  props?: string[];
  location: string;
  image_url?: string;
  generated_at?: string;
  model_used?: string;
}

export interface RawComicPage {
  page_number: number;
  panels: RawComicPanel[];
}

export interface RawVideoFrame {
  frame_number: number;
  image_prompt: string;
  video_prompt?: string;
  dialogue_prompt?: DialoguePrompt | string | Record<string, unknown>;
  sound_prompt?: string;
  camera: string;
  duration?: string;
  characters: string[];
  props?: string[];
  location: string;
  image_url?: string;
  video_url?: string;
  generated_at?: string;
  model_used?: string;
}

export interface RawVideoScene {
  scene_number: number;
  title?: string;
  frames: RawVideoFrame[];
}

export interface StoryboardPackage {
  frames: RawStoryboardFrame[];
  total_frames: number;
  reference_urls: Record<string, string>;
  [key: string]: unknown;
}

export interface ComicPackage {
  pages: RawComicPage[];
  total_pages: number;
  aspect_ratio: string;
  style_guide?: Record<string, string>;
  reference_urls: Record<string, string>;
  [key: string]: unknown;
}

export interface VideoPackage {
  scenes: RawVideoScene[];
  total_scenes: number;
  reference_urls: Record<string, string>;
  [key: string]: unknown;
}
