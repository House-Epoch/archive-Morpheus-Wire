/**
 * Lucid Lines AI - Shared Type Definitions
 * Core types used across frontend and backend.
 */

// ============ Project Types ============

export interface Project {
  id: string;
  name: string;
  description: string;
  createdAt: string;
  updatedAt: string;
  settings: ProjectSettings;
}

export interface ProjectSettings {
  defaultModel: string;
  contextBudget: number;
  autoSave: boolean;
}

// ============ World Bible Types ============

export interface Character {
  id: string;
  name: string;
  type: 'major' | 'supporting' | 'minor';
  role: string;
  description: string;
  appearance: CharacterAppearance;
  personality: CharacterPersonality;
  background: CharacterBackground;
  relationships: Relationship[];
  referenceImages: string[];
  color: string;
}

export interface CharacterAppearance {
  age: string;
  gender: string;
  height: string;
  build: string;
  hair: string;
  eyes: string;
  distinguishingFeatures: string[];
  clothing: string;
}

export interface CharacterPersonality {
  traits: string[];
  strengths: string[];
  weaknesses: string[];
  fears: string[];
  desires: string[];
  speechPattern: string;
}

export interface CharacterBackground {
  origin: string;
  occupation: string;
  education: string;
  significantEvents: string[];
  secrets: string[];
}

export interface Relationship {
  targetId: string;
  targetName: string;
  type: string;
  description: string;
  dynamic: string;
}

export interface Location {
  id: string;
  name: string;
  type: 'major' | 'minor';
  description: string;
  atmosphere: string;
  significance: string;
  connectedLocations: string[];
  referenceImages: string[];
  color: string;
}

export interface Faction {
  id: string;
  name: string;
  description: string;
  goals: string[];
  members: string[];
  allies: string[];
  enemies: string[];
  color: string;
}

export interface Prop {
  id: string;
  name: string;
  type: 'major' | 'minor';
  description: string;
  significance: string;
  owner: string;
  referenceImages: string[];
}

export interface WorldBible {
  characters: Character[];
  locations: Location[];
  factions: Faction[];
  props: Prop[];
  worldRules: string[];
  themes: string[];
}

// ============ Narrative Types ============

export interface NarrativeOutline {
  id: string;
  title: string;
  level: 'series' | 'season' | 'episode';
  parentId?: string;
  children: string[];
  plotPoints: PlotPoint[];
  arcs: Arc[];
}

export interface PlotPoint {
  id: string;
  title: string;
  description: string;
  type: 'critical' | 'minor';
  position: TemporalPosition;
  tension: TensionMarker;
  characters: string[];
  locations: string[];
  status: 'planned' | 'written' | 'revised';
}

export interface Arc {
  id: string;
  name: string;
  type: 'main' | 'subplot' | 'character';
  description: string;
  startPoint: string;
  endPoint: string;
  plotPoints: string[];
  color: string;
}

export interface TensionMarker {
  level: number; // 0-100
  category: 'mortal' | 'social' | 'psychological' | 'resource' | 'mystery' | 'stakes';
  relief?: ReliefMarker;
}

export interface ReliefMarker {
  flavor: 'relief' | 'triumph' | 'grief' | 'peace' | 'joy' | 'bittersweet' | 'hollow';
  cost: 'free' | 'fair' | 'costly' | 'pyrrhic';
}

export interface TemporalPosition {
  series: number;
  season: number;
  episode: number;
  beat: number;
}

// ============ Script Types ============

export interface Script {
  id: string;
  title: string;
  episodes: Episode[];
}

export interface Episode {
  id: string;
  number: number;
  title: string;
  synopsis: string;
  scenes: Scene[];
}

export interface Scene {
  id: string;
  number: number;
  heading: string;
  location: string;
  timeOfDay: string;
  description: string;
  beats: Beat[];
}

export interface Beat {
  id: string;
  number: number;
  type: 'action' | 'dialogue' | 'transition' | 'description';
  content: string;
  character?: string;
  parenthetical?: string;
  notes?: string;
}

// ============ Visual Script Types ============

export interface VisualScript {
  id: string;
  episodeId: string;
  frames: Frame[];
}

export interface Frame {
  id: string;
  number: number;
  sceneId: string;
  beatId: string;
  shotType: ShotType;
  cameraAngle: CameraAngle;
  cameraMovement?: string;
  description: string;
  dialogue?: string;
  soundEffects?: string[];
  music?: string;
  duration: number; // seconds
  imageUrl?: string;
  imagePrompt?: string;
  status: 'pending' | 'generating' | 'complete' | 'error';
}

export type ShotType =
  | 'extreme_wide'
  | 'wide'
  | 'full'
  | 'medium_wide'
  | 'medium'
  | 'medium_close'
  | 'close'
  | 'extreme_close'
  | 'insert';

export type CameraAngle =
  | 'eye_level'
  | 'low_angle'
  | 'high_angle'
  | 'birds_eye'
  | 'worms_eye'
  | 'dutch_angle'
  | 'over_shoulder'
  | 'pov';

// ============ Graph Types ============

export interface GraphNode {
  id: string;
  internalId: string;
  type: string;
  typeDisplay: string;
  name: string;
  displayName: string;
  color: string;
  importance: number;
  x?: number;
  y?: number;
  metadata?: Record<string, unknown>;
}

export interface GraphEdge {
  source: string;
  target: string;
  sourceId: string;
  targetId: string;
  relation: string;
  relationDisplay: string;
  label: string;
  weight: number;
}

export interface ContextGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

// ============ API Types ============

export interface ApiResponse<T> {
  success: boolean;
  data?: T;
  error?: string;
  message?: string;
}

export interface GenerationStatus {
  id: string;
  status: 'pending' | 'processing' | 'complete' | 'error';
  progress: number;
  message?: string;
  result?: unknown;
}

