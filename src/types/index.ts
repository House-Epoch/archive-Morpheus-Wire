import type { InferSelectModel, InferInsertModel } from 'drizzle-orm';
import type {
  users,
  projects,
  sources,
  worldContext,
  entities,
  entityFields,
  entitySubEntries,
  entityEvidence,
  entityGlyphs,
  entityAliases,
  entityRelationships,
  points,
  beats,
  beatAttachments,
  sceneEntityPresence,
  pointGlyphs,
  frameComponents,
  narrativeThreads,
  threadPoints,
  sceneTags,
  characterStates,
  contextChainCache,
  pendingIRRecords,
  jobs,
} from '../db/schema.js';

// --- Select Types (read from DB) ---

export type User = InferSelectModel<typeof users>;
export type Project = InferSelectModel<typeof projects>;
export type Source = InferSelectModel<typeof sources>;
export type WorldContext = InferSelectModel<typeof worldContext>;
export type Entity = InferSelectModel<typeof entities>;
export type EntityField = InferSelectModel<typeof entityFields>;
export type EntityEvidence = InferSelectModel<typeof entityEvidence>;
export type EntityGlyph = InferSelectModel<typeof entityGlyphs>;
export type EntityAlias = InferSelectModel<typeof entityAliases>;
export type EntityRelationship = InferSelectModel<typeof entityRelationships>;
export type Point = InferSelectModel<typeof points>;
export type Beat = InferSelectModel<typeof beats>;
export type BeatAttachment = InferSelectModel<typeof beatAttachments>;
export type SceneEntityPresence = InferSelectModel<typeof sceneEntityPresence>;
export type EntitySubEntry = InferSelectModel<typeof entitySubEntries>;
export type SceneTag = InferSelectModel<typeof sceneTags>;
export type CharacterState = InferSelectModel<typeof characterStates>;
export type ContextCacheEntry = InferSelectModel<typeof contextChainCache>;
export type PendingIRRecord = InferSelectModel<typeof pendingIRRecords>;
/** @deprecated Use SceneEntityPresence */
export type PointCharacter = SceneEntityPresence;
export type PointGlyph = InferSelectModel<typeof pointGlyphs>;
export type FrameComponent = InferSelectModel<typeof frameComponents>;
export type NarrativeThread = InferSelectModel<typeof narrativeThreads>;
export type ThreadPoint = InferSelectModel<typeof threadPoints>;
export type Job = InferSelectModel<typeof jobs>;

// --- Insert Types (write to DB) ---

export type NewUser = InferInsertModel<typeof users>;
export type NewProject = InferInsertModel<typeof projects>;
export type NewSource = InferInsertModel<typeof sources>;
export type NewWorldContext = InferInsertModel<typeof worldContext>;
export type NewEntity = InferInsertModel<typeof entities>;
export type NewEntityField = InferInsertModel<typeof entityFields>;
export type NewEntityEvidence = InferInsertModel<typeof entityEvidence>;
export type NewEntityGlyph = InferInsertModel<typeof entityGlyphs>;
export type NewEntityAlias = InferInsertModel<typeof entityAliases>;
export type NewEntityRelationship = InferInsertModel<typeof entityRelationships>;
export type NewPoint = InferInsertModel<typeof points>;
export type NewBeat = InferInsertModel<typeof beats>;
export type NewBeatAttachment = InferInsertModel<typeof beatAttachments>;
export type NewSceneEntityPresence = InferInsertModel<typeof sceneEntityPresence>;
export type NewEntitySubEntry = InferInsertModel<typeof entitySubEntries>;
export type NewSceneTag = InferInsertModel<typeof sceneTags>;
export type NewCharacterState = InferInsertModel<typeof characterStates>;
/** @deprecated Use NewSceneEntityPresence */
export type NewPointCharacter = NewSceneEntityPresence;
export type NewPointGlyph = InferInsertModel<typeof pointGlyphs>;
export type NewFrameComponent = InferInsertModel<typeof frameComponents>;
export type NewNarrativeThread = InferInsertModel<typeof narrativeThreads>;
export type NewThreadPoint = InferInsertModel<typeof threadPoints>;
export type NewJob = InferInsertModel<typeof jobs>;

// --- Auth ---

export interface JwtPayload {
  id: string;
  email: string;
}

// --- API ---

export interface ApiResponse<T = unknown> {
  success: boolean;
  data?: T;
  error?: string;
}

export interface PaginatedResponse<T = unknown> extends ApiResponse<T[]> {
  total: number;
  page: number;
  limit: number;
}

// --- Pipeline ---

export type BootstrapStage =
  | 'ingest'
  | 'extract_entities'
  | 'awaiting_confirmation'
  | 'extract_points'
  | 'world_context'
  | 'threading'
  | 'glyphing'
  | 'image_generation'
  | 'complete';

export interface JobProgress {
  jobId: string;
  stage: BootstrapStage;
  progress: number;
  message: string;
}

// --- Chronograph ---

export interface ThreadTrack {
  threadId: string;
  threadName: string;
  color: string;
  threadType?: string;
  description?: string;
  dataPoints: ChronographDataPoint[];
  narrativeType?: 'character_arc' | 'story_narrative' | 'main_plot';
  isMainPlot?: boolean;
}

export interface ChronographDataPoint {
  pointId: string;
  position: number;
  intensity: number;
  title: string;
  entityNames?: string[];
  summary?: string;
  pointClass?: 'coarse' | 'grain';
  coarseLevel?: number | null;
  grainLevel?: number | null;
}

export interface ChronographColumn {
  id: string;
  label: string;
  ordinal: number;
  scopeLevel: 'cp2' | 'cp1' | 'gp1';
  parentPointId?: string | null;
  startPosition?: number;
  endPosition?: number;
}

export interface CP2Container {
  id: string;
  label: string;
  ordinal: number;
  mediumLabel: string;
  startPosition: number;
  endPosition: number;
}

export interface ChronographResponse {
  threadTracks: ThreadTrack[];
  pointCount: number;
  columns?: ChronographColumn[];
  cp2Containers?: CP2Container[];
}
