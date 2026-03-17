/**
 * Lucidboard type definitions — ported from Project Greenlight.
 * Adapted to Lucid Lines GP2/Beat structure (◈SBD-BRD, ◈GP-2).
 *
 * DATA MODEL CHANGES vs Greenlight:
 *   id        → beatShot.id
 *   itemPath  → pointId (GP2 scope point ID)
 *   label     → beat label from SCOPE_LABELS (gp2)
 *   groupLabel → CP1 unit label (gp1, e.g. "Scene 1")
 *   imagePrompt → beatShot.prompt
 *   imageUrl  → beatShot.imageUrl
 *
 * VIDEO: Beat shots are images only (◈SBD-BS). Video generation removed.
 * FORMAT: Series/Feature → storyboard (16:9), Comic → comic (3:4).
 */

// Layers supported per format
export type LayerType = 'IMAGE' | 'DIALOGUE';

export interface FormatConfig {
  format: 'storyboard' | 'comic';
  layers: LayerType[];
  aspectRatio: '16:9' | '3:4';
  cardLabel: string;   // e.g. "Beat"
  groupLabel: string;  // e.g. "Scene" | "Page"
}

// Series/Feature → storyboard (16:9); Comic → comic (3:4)
export const FORMAT_CONFIGS: Record<string, FormatConfig> = {
  storyboard: {
    format: 'storyboard',
    layers: ['IMAGE', 'DIALOGUE'],
    aspectRatio: '16:9',
    cardLabel: 'Beat',
    groupLabel: 'Scene',
  },
  comic: {
    format: 'comic',
    layers: ['IMAGE', 'DIALOGUE'],
    aspectRatio: '3:4',
    cardLabel: 'Beat',
    groupLabel: 'Page',
  },
};

// Normalized timeline card — maps to GP2 beat + BeatShot entity
export interface TimelineCard {
  id: string;               // beatShot.id
  pointId: string;          // GP2 scope point ID (Greenlight: itemPath)
  label: string;            // beat label, e.g. "Beat 3" from SCOPE_LABELS gp2
  groupLabel: string;       // CP1 label, e.g. "Scene 2" (Greenlight: groupLabel)
  groupNumber: number;
  imagePrompt: string;      // beatShot.prompt (Greenlight: imagePrompt)
  imageUrl: string | null;  // beatShot.imageUrl
  generatedAt: string | null;
  aspectRatio: '16:9' | '3:4';
  camera?: string;
  characters: string[];
  props?: string[];
  location?: string;
  caption?: string;
  beat?: string;            // beat prose description
  notes?: string;
  dialogue?: string;
  duration?: string;        // e.g. '4s' — controls timeline width
  trimIn?: number;          // seconds trimmed from start
  trimOut?: number;         // seconds trimmed from end
}

// Generation state
export type CardGenState = 'idle' | 'generating' | 'complete' | 'error';

export interface CardGenStatus {
  state: CardGenState;
  error?: string;
  generationTimeMs?: number;
}

// API response — /beat-shots/generate
export interface BeatShotGenerateResponse {
  success: boolean;
  image_url?: string;
  generation_time_ms?: number;
  error?: string;
}

// API response — /beat-shots/:id PUT
export interface BeatShotUpdateResponse {
  success: boolean;
  updated_point_id: string;
}

// API response — /beat-shots/:id DELETE
export interface BeatShotDeleteResponse {
  success: boolean;
}
