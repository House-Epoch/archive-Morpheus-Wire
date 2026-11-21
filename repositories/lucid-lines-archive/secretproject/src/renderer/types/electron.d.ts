// Type declarations for the preload API exposed via contextBridge
// Row types match SQLite table schemas (all fields TEXT except explicit numeric columns)

export interface ProjectMeta {
  id: string;
  name: string;
  path?: string;
  scope?: string;
  createdAt?: string;
}

// ─── Entity Row Types (match DB columns) ──────────────────────────

export interface CharacterRow {
  id: string;
  name: string;
  aliases: string | null;
  role: string | null;
  species: string | null;
  age: string | null;
  gender: string | null;
  appearance: string | null;
  distinguishing_features: string | null;
  clothing: string | null;
  personality: string | null;
  motivations: string | null;
  fears: string | null;
  flaws: string | null;
  habits: string | null;
  skills: string | null;
  weaknesses: string | null;
  speech_pattern: string | null;
  vocabulary: string | null;
  catchphrases: string | null;
  arc_start: string | null;
  arc_end: string | null;
  arc_transformations: string | null;
  notes: string | null;
}

export interface LocationRow {
  id: string;
  name: string;
  type: string | null;
  visual: string | null;
  auditory: string | null;
  atmosphere: string | null;
  significance: string | null;
  inhabitants: string | null;
  rules: string | null;
  state_changes: string | null;
}

export interface FactionRow {
  id: string;
  name: string;
  type: string | null;
  goal_public: string | null;
  goal_hidden: string | null;
  structure: string | null;
  leader: string | null;
  members: string | null;
  territories: string | null;
  resources: string | null;
  theme: string | null;
}

export interface PropRow {
  id: string;
  name: string;
  type: string | null;
  description: string | null;
  significance: string | null;
  history: string | null;
  states: string | null;
}

export interface NarrativeRow {
  id: string;
  name: string;
  description: string | null;
  type: string | null;
  status: string | null;
}

export interface StructureRow {
  id: string;
  type: string;
  title: string;
  idx: number;
  parent_id: string | null;
  summary: string | null;
  narratives: string | null;
  characters: string | null;
  locations: string | null;
}

export interface WorldParamsRow {
  id: number;
  principles: string | null;
  tech_level: string | null;
  tech_notable: string | null;
  clothing: string | null;
  traditions: string | null;
  social_norms: string | null;
  governance: string | null;
  laws: string | null;
  social_structure: string | null;
  geography: string | null;
  regions: string | null;
  climate: string | null;
  calendar_system: string | null;
  current_period: string | null;
  central_conflict: string | null;
  conflict_factions: string | null;
  conflict_stakes: string | null;
  genre: string | null;
  tone: string | null;
  themes: string | null;
  species: string | null;
  species_traits: string | null;
  aging_rules: string | null;
  lifespans: string | null;
  historical_events: string | null;
}

export interface EntityProfileRow {
  id: number;
  entity_name: string;
  entity_type: string;
  field_name: string;
  field_value: string | null;
  knowledge_state: string;
  graph_phase: string | null;
  source: string;
  model: string | null;
  generated_at: string;
}

export interface GraphSignalRow {
  id: number;
  entity_id: string;
  entity_name: string;
  pagerank: number;
  betweenness: number;
  degree_centrality: number;
  community_id: string | null;
  importance_composite: number;
  graph_mode: string;
}

export interface BibleSummary {
  characters: number;
  locations: number;
  factions: number;
  props: number;
  narratives: number;
  structure: number;
  characterRelationships: number;
  factionRelationships: number;
  coOccurrences: number;
  totalTokens: number;
  totalDurationMs: number;
}

export interface CharacterDetailResult {
  name: string;
  profiles: EntityProfileRow[];
}

// ─── Point Row (matches points table from point-crud) ────────────

export interface PointRow {
  id: string;
  project_id: string;
  parent_id: string | null;
  tier: string;
  point_type: string;
  idx: number;
  title: string;
  content_dialogue: string | null;
  content_visual: string | null;
  content_action: string | null;
  content_state: string | null;
  narrative_thread_id: string | null;
  tension_score: number | null;
  signaled: number;
  created_at: string;
  updated_at: string;
}

export interface SaveWarning {
  severity: 'high' | 'medium' | 'low';
  message: string;
}

export interface SaveResult {
  saved: boolean;
  warnings: SaveWarning[];
  timestamp: string;
}

// ─── Context Resolution (Input Judge) ─────────────────────────────

export interface FieldRequestForm {
  selectedEntityIds: string[];
  strategy: 'entity_scaffold' | 'point_chain' | 'world_context' | 'hybrid';
  scopePointId: string | null;
  reasoning: string;
}

export interface JudgeResult {
  fieldRequest: FieldRequestForm;
  response: string;
  contextUsed: string;
  models: { phase1: string; phase2: string };
}

// ─── Narrative Data (Chronograph) ─────────────────────────────────

export interface TensionPoint {
  position_pct: number;
  tension_value: number;
  segment_label: string | null;
  contributing_factors: string | null;
}

export interface EmotionalSlice {
  position_pct: number;
  hostile: number; warm: number; tense: number;
  fearful: number; playful: number; reverent: number; neutral: number;
  dominant_emotion: string | null;
  segment_label: string | null;
}

export interface PacingSlice {
  position_pct: number;
  entity_density: number;
  dialogue_ratio: number;
  action_density: number;
  pace_score: number;
  pace_label: string | null;
}

export interface NarrativeAnchor {
  anchor_type: string;
  label: string;
  description: string | null;
  story_pct: number | null;
  characters_involved: string | null;
  tension_before: number | null;
  tension_after: number | null;
}

export interface SceneBeat {
  scene_index: number;
  scene_label: string | null;
  beat_type: string | null;
  tension_level: number | null;
  dominant_emotion: string | null;
}

export interface CharacterArc {
  entity_name: string;
  arc_type: string | null;
  start_state: string | null;
  end_state: string | null;
  trajectory: number | null;
  intensity: number | null;
}

export interface ThematicThread {
  theme_name: string;
  description: string | null;
  characters_embodying: string | null;
  peak_pct: number | null;
}

export interface NarrativeProfileBeat {
  field_name: string;
  field_label: string | null;
  field_value: string | null;
  story_pct_start: number | null;
  story_pct_end: number | null;
  tension_level: number | null;
}

// ─── Continuity ───────────────────────────────────────────────────

export interface ContinuityConflict {
  id: string;
  severity: 'high' | 'medium' | 'low';
  changeType: string;
  entityName: string | null;
  fieldName: string | null;
  oldValue: string | null;
  newValue: string | null;
  conflictingPointId: string;
  conflictingPointTitle: string;
  conflictingContent: string | null;
  reason: string;
}

export interface ContinuityResult {
  conflicts: ContinuityConflict[];
  signaledPointsChecked: number;
  changesChecked: number;
}

export interface FixSuggestion {
  conflictId: string;
  suggestion: string;
  fixType: 'update_point' | 'update_entity' | 'dismiss';
  confidence: number;
}

// ─── Prompt Generation ────────────────────────────────────────────

export interface BeatPrompt {
  pointId: string;
  pointTitle: string;
  breadcrumb: string;
  prompt: string;
  promptType: 'dialogue' | 'visual' | 'action' | 'state' | 'general';
}

export interface PromptGenerationResult {
  prompts: BeatPrompt[];
  model: string;
  generatedAt: string;
}

// ─── Electron API ─────────────────────────────────────────────────

export interface ElectronAPI {
  project: {
    list: () => Promise<ProjectMeta[]>;
    create: (params: { name: string; scope: string; seasons?: number; episodes?: number; pitchIdea?: string }) => Promise<{ id: string; name: string }>;
    open: (projectId: string) => Promise<ProjectMeta>;
    close: () => Promise<void>;
    getMetadata: () => Promise<ProjectMeta>;
  };
  entities: {
    getCharacters: () => Promise<CharacterRow[]>;
    getLocations: () => Promise<LocationRow[]>;
    getFactions: () => Promise<FactionRow[]>;
    getProps: () => Promise<PropRow[]>;
    getNarratives: () => Promise<NarrativeRow[]>;
    getStructure: () => Promise<StructureRow[]>;
    getWorldParams: () => Promise<WorldParamsRow | null>;
    getCharacterDetail: (name: string) => Promise<CharacterDetailResult | null>;
    getEntityProfiles: (name: string) => Promise<EntityProfileRow[]>;
    getGraphSignals: () => Promise<GraphSignalRow[]>;
    getBibleSummary: () => Promise<BibleSummary>;
    // Mutations
    createEntity: (type: string, data: Record<string, string | null>) => Promise<unknown>;
    updateEntity: (type: string, id: string, fields: Record<string, string | null>) => Promise<unknown>;
    deleteEntity: (type: string, id: string) => Promise<{ deleted: boolean }>;
    updateWorldParams: (params: Record<string, string | null>) => Promise<WorldParamsRow>;
  };
  point: {
    create: (parentId: string | null, tier: string, title: string, opts?: Record<string, unknown>) => Promise<PointRow>;
    children: (parentId: string | null) => Promise<PointRow[]>;
    get: (pointId: string) => Promise<PointRow | null>;
    byTier: (tier?: string) => Promise<PointRow[]>;
    signaled: () => Promise<PointRow[]>;
    update: (pointId: string, fields: Record<string, unknown>) => Promise<PointRow>;
    delete: (pointId: string) => Promise<{ deleted: boolean }>;
    reorder: (pointId: string, newIdx: number) => Promise<void>;
    signal: (pointId: string, reason?: string) => Promise<void>;
    unsignal: (pointId: string, reason?: string) => Promise<void>;
    ancestors: (pointId: string) => Promise<PointRow[]>;
  };
  save: {
    commit: (source: string) => Promise<SaveResult>;
    pending: () => Promise<{ count: number }>;
  };
  narrative: {
    tensionCurve: () => Promise<TensionPoint[]>;
    emotionalThroughline: () => Promise<EmotionalSlice[]>;
    pacingRhythm: () => Promise<PacingSlice[]>;
    anchors: () => Promise<NarrativeAnchor[]>;
    sceneBeats: () => Promise<SceneBeat[]>;
    characterArcs: () => Promise<CharacterArc[]>;
    storyRoles: () => Promise<unknown[]>;
    conflictPairs: () => Promise<unknown[]>;
    thematicThreads: () => Promise<ThematicThread[]>;
    profile: () => Promise<NarrativeProfileBeat[]>;
  };
  continuity: {
    check: () => Promise<ContinuityResult>;
    suggestFixes: (conflicts: ContinuityConflict[]) => Promise<{ suggestions: FixSuggestion[]; model: string }>;
  };
  context: {
    resolve: (query: string, options?: { pointId?: string; maxResponseTokens?: number; forceEntityIds?: string[]; forceStrategy?: string }) => Promise<JudgeResult>;
    clearCache: () => Promise<{ cleared: boolean }>;
  };
  prompt: {
    generate: (parentId: string | null, options?: { promptType?: string; maxBeats?: number }) => Promise<PromptGenerationResult>;
    single: (pointId: string, promptType?: string) => Promise<BeatPrompt>;
  };
  export: {
    worldBible: () => Promise<{ exported: boolean; path?: string }>;
    profiles: () => Promise<{ exported: boolean; path?: string }>;
    outline: () => Promise<{ exported: boolean; path?: string }>;
  };
  engine: {
    runPipeline: (scriptPath: string, options?: Record<string, unknown>) => Promise<unknown>;
    runGraph: (mode: 'source' | 'canon') => Promise<unknown>;
    runNarrative: () => Promise<unknown>;
    detectChanges: () => Promise<unknown>;
    reactToChanges: () => Promise<unknown>;
  };
  account: {
    getPreferences: () => Promise<Record<string, unknown>>;
    setPreference: (key: string, value: unknown) => Promise<void>;
  };
  files: {
    openFileDialog: (filters?: Array<{ name: string; extensions: string[] }>) => Promise<string[] | null>;
    openDirectoryDialog: () => Promise<string | null>;
  };
  on: (channel: string, callback: (...args: unknown[]) => void) => () => void;
}

declare global {
  interface Window {
    api: ElectronAPI;
  }
}
