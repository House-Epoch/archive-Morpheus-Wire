// Morpheus Studio Types

export type ProjectStatus = 
  | 'draft'
  | 'onboarding'
  | 'skeleton_review'
  | 'generating_assets'
  | 'entity_review'
  | 'generating_references'
  | 'reference_review'
  | 'generating_script'
  | 'script_review'
  | 'generating_frames'
  | 'timeline_review'
  | 'generating_video'
  | 'video_review'
  | 'generating_export'
  | 'complete';

export type CreativityLevel = 'strict' | 'balanced' | 'creative';

export type ProjectScope = 'film' | 'short_story' | 'comic' | 'trailer' | 'music_video' | 'agnostic';

export type BeatBudget = 'auto' | number;

export type EntityType = 'cast' | 'cast_age' | 'cast_variant' | 'location' | 'prop';

export type TabType = 'outline' | 'script' | 'cut' | 'cast' | 'locations' | 'props' | 'storyboard' | 'video' | 'pages' | 'output';

/** A rendered comic page (graph-v5 PageNode) as the studio sees it. */
export interface ComicPage {
  id: string;
  sceneId: string;
  number: number;
  sequence: number;
  frameIds: string[];
  beatIds: string[];
  imageUrl: string | null;
  thumbnailUrl: string | null;
  imagePath: string;
  status: string;
}

export type GenerationMode = 'guided' | 'assisted' | 'open';

export type ExecutionTransportState =
  | 'idle'
  | 'awaiting_user_gate'
  | 'queued'
  | 'replanning'
  | 'generating'
  | 'blocked'
  | 'failed'
  | 'complete'
  | 'paused';

export type ExecutionStatusClass =
  | 'complete'
  | 'failed_blocking'
  | 'failed_nonblocking'
  | 'incomplete'
  | 'waiting'
  | 'degraded'
  | 'cancelled'
  | 'credit_stop'
  | 'generating'
  | 'queued'
  | 'awaiting_user_gate';

export type PackageReadiness =
  | 'waiting_for_story_atom'
  | 'waiting_for_reference'
  | 'waiting_for_parent'
  | 'ready_for_generation'
  | 'awaiting_user_gate'
  | 'queued'
  | 'generating'
  | 'complete'
  | 'failed'
  | 'stale';

export type ExecutionAction = 'none' | 'wait' | 'review_gate' | 'replan' | 'retry' | 'resume';

export interface RevisionAlignment {
  current?: string | null;
  package?: string | null;
  input?: string | null;
  expected?: string | null;
  artifact?: string | null;
  retryScope?: string | null;
  match?: boolean | null;
}

/** Stable API state. `displayMessage` is safe for member-facing surfaces. */
export interface ExecutionState {
  requiresUserInput?: boolean;
  recoveryMode?: 'automatic' | 'system' | null;
  state: ExecutionTransportState;
  readiness?: PackageReadiness | string | null;
  reasonCode?: string | null;
  /** Typed subsystem ownership; null means the backend deliberately did not guess. */
  failureOwner?: 'story_atom' | 'morpheus' | 'provider' | 'account' | null;
  displayMessage: string;
  action: ExecutionAction;
  retryable: boolean;
  lane?: string | null;
  jobKey?: string | null;
  packageId?: string | null;
  gate?: string | null;
  revisions?: RevisionAlignment | null;
  revisionState?: 'current' | 'stale' | 'missing' | 'unavailable' | 'unbound' | string | null;
  replanRequired?: boolean;
  resolutionAction?: string | null;
  fence?: {
    version?: number | string | null;
    expiresAt?: string | null;
    blockedByJobKey?: string | null;
  } | null;
  retryTargets?: string[] | null;
  updatedAt?: string | null;
  source?: string | null;
  statusClass?: ExecutionStatusClass | string | null;
  blocking?: boolean;
  diagnostic?: {
    operation?: string;
    stage?: string;
    packageId?: string;
    cid?: string;
    authoringRevision?: string;
    status?: string;
    blocking?: boolean;
    retryable?: boolean;
    expectedInputs?: string[];
    resolvedInputs?: string[];
    missingInputs?: string[];
    provider?: string;
    providerRequestId?: string;
    providerStatus?: string;
    artifactStatus?: string;
    storageStatus?: string;
    providerCost?: string;
    creditsCharged?: string;
    rootError?: string;
    failureClass?: string;
    failureDetail?: string;
    upstreamOperation?: string;
    retryTarget?: string;
    startedAt?: string;
    completedAt?: string;
  } | null;
}

export interface RecoveryLaneState extends ExecutionState {
  expected: number;
  complete: number;
  ready: boolean;
  recoverable: boolean;
  retryTargets: string[];
  missing: string[];
  failed: string[];
  stale: string[];
  blocked: string[];
  inFlight: string[];
  fulfilled?: string[];
  pending?: string[];
  details?: Record<string, unknown>;
}

export type WorkspaceRecovery = Record<string, RecoveryLaneState>;

export interface ProjectPipelineJobSummary {
  key: string;
  status: string;
  progress: number;
  message?: string | null;
  cancelRequested?: boolean;
  updatedAt?: Date | null;
  execution?: ExecutionState | null;
}

export type MediaView = 'prompt' | 'image' | 'video';

/** Clip playback preference shared by the Video tab and the timeline player. */
export type VideoPlaybackMode = 'single' | 'playthrough';

export type VisualReferenceType = '' | 'cast' | 'location' | 'prop' | 'aesthetic';

export type MediaStyle =
  | 'new_digital_anime'
  | 'live_retro_grain'
  | 'chiaroscuro_live'
  | 'chiaroscuro_3d'
  | 'chiaroscuro_anime'
  | 'black_ink_anime'
  | 'live_soft_light'
  | 'live_clear'
  | 'claymation'
  | '2d_animation'
  | 'western_comic';

export const MEDIA_STYLES: { id: MediaStyle; name: string; description: string; thumbnailUrl?: string; videoModel: string; videoProvider: 'Replicate' | 'xAI' }[] = [
  { id: 'new_digital_anime', name: 'New Digital Anime', description: 'High-fidelity polished anime rendering with clean linework and gradient shading.', thumbnailUrl: '/media-styles/new_digital_anime.jpg', videoModel: 'Seedance 2.5', videoProvider: 'Replicate' },
  { id: 'live_retro_grain', name: 'Live Retro Grain', description: 'Warm live-action analog film emulation with fine grain and nostalgic studio softness.', thumbnailUrl: '/media-styles/live_retro_grain.jpg', videoModel: 'Grok Imagine Video 1.5', videoProvider: 'xAI' },
  { id: 'chiaroscuro_live', name: 'Chiaroscuro Live', description: 'Moody live-action lighting with practical glow, deep shadows, and rich cinematic contrast.', thumbnailUrl: '/media-styles/chiaroscuro_live.jpg', videoModel: 'Grok Imagine Video 1.5', videoProvider: 'xAI' },
  { id: 'chiaroscuro_3d', name: 'Chiaroscuro 3D', description: 'High-contrast 3D rendered worlds with dramatic light falloff and stylized night atmospheres.', thumbnailUrl: '/media-styles/chiaroscuro_3d.jpg', videoModel: 'Seedance 2.5', videoProvider: 'Replicate' },
  { id: 'chiaroscuro_anime', name: 'Chiaroscuro Anime', description: 'Anime rendering pushed into dramatic warm-vs-cool contrast and shadow-heavy compositions.', thumbnailUrl: '/media-styles/chiaroscuro_anime.jpg', videoModel: 'Seedance 2.5', videoProvider: 'Replicate' },
  { id: 'black_ink_anime', name: 'Black Ink Anime', description: 'Gritty cel-shaded animation with thick ink lines, stark blacks, and retro broadcast texture.', thumbnailUrl: '/media-styles/black_ink_anime.jpg', videoModel: 'Seedance 2.5', videoProvider: 'Replicate' },
  { id: 'live_soft_light', name: 'Live Soft Light', description: 'Bright live-action softness with pastel warmth, shallow depth, and polished nostalgic film tone.', thumbnailUrl: '/media-styles/live_soft_light.jpg', videoModel: 'Grok Imagine Video 1.5', videoProvider: 'xAI' },
  { id: 'live_clear', name: 'Live Clear', description: 'Sharp modern live-action clarity with hard directional light and clean digital precision.', thumbnailUrl: '/media-styles/live_clear.jpg', videoModel: 'Grok Imagine Video 1.5', videoProvider: 'xAI' },
  { id: 'claymation', name: 'Claymation', description: 'Handcrafted stop-motion clay with sculpted plasticine texture, thumbprints, and miniature-set depth.', thumbnailUrl: '/media-styles/claymation.jpg', videoModel: 'Seedance 2.5', videoProvider: 'Replicate' },
  { id: '2d_animation', name: '2d Animation', description: 'Clean flat-color cel animation with confident uniform linework and smooth painted backgrounds.', thumbnailUrl: '/media-styles/2d_animation.jpg', videoModel: 'Seedance 2.5', videoProvider: 'Replicate' },
  { id: 'western_comic', name: 'Western Comic', description: 'Inked comic-book illustration with bold outlines, expressive hatching, and halftone-accented color.', thumbnailUrl: '/media-styles/western_comic.jpg', videoModel: 'Grok Imagine Video 1.5', videoProvider: 'xAI' },
];

export interface Project {
  id: string;
  /** Observed shared display-metadata revision; absent means writes are unavailable. */
  metadataRevision?: number | null;
  ulid?: string | null;
  name: string;
  description: string;
  status: ProjectStatus;
  createdAt: Date;
  updatedAt: Date;
  lastOpenedAt?: Date | null;
  creativityLevel: CreativityLevel;
  projectScope: ProjectScope;
  // Ordered active scopes, primary first. Optional because legacy project
  // summaries only carry the single projectScope mirror.
  projectScopes?: ProjectScope[];
  beatBudget: BeatBudget;
  generationMode: GenerationMode;
  mediaStyle?: MediaStyle | string;
  progress: number;
  pipelineJob?: ProjectPipelineJobSummary | null;
  coverImageUrl?: string | null;
  coverSummary?: string | null;
  coverGenerationStatus?: string | null;
  /** How this project stores story. Story Atom is the only story model. */
  storySource?: 'story_atom' | 'empty' | 'unknown' | string;
  /** Absolute local file system directory when running in local desktop mode. */
  localPath?: string;
}

export interface CreativeConcept {
  title: string;
  logline: string;
  synopsis: string;
  tone: string;
  genre: string;
  sourceText?: string;
  sourceDocuments?: SourceDocument[];
  visualReferences?: VisualReferenceSeed[];
  // The rest of what the onboarding wizard collected. Read-back only — the
  // wizard writes these through CreativeConceptAPI.set (and the media style
  // through MediaStyleAPI once media exists, which is a priced change).
  mediaStyle?: string;
  mediaStylePrefix?: string;
  projectScopes?: string[];
  frameBudget?: number | string;
  expandPrompt?: boolean;
  creativityLevel?: string;
  conceptSubmittedAt?: string;
}

export interface SourceDocument {
  name: string;
  path: string;
  size: number;
  text: string;
  truncated?: boolean;
}

export interface VisualReferenceSeed {
  id?: string;
  path: string;
  filename?: string;
  label?: string;
  name?: string;
  type?: VisualReferenceType;
  source?: string;
  imageUrl?: string | null;
}

export interface CreativeOutlineSummary {
  foundationExcerpt?: string;
  storyPremise?: string;
  arcSummary?: string;
  thematicThroughLines?: string[];
  sceneCount?: number;
  sceneTitles?: string[];
  entityCounts?: {
    cast?: number;
    locations?: number;
    props?: number;
  };
}

export interface CreativeOutlineBible {
  cast: Record<string, unknown>[];
  locations: Record<string, unknown>[];
  props: Record<string, unknown>[];
  narratives?: Array<{
    id: string;
    title: string;
    /** Optional alias some graph projections may still send. */
    name?: string;
    description: string;
    eventIds?: string[];
    sceneIds?: string[];
    castIds?: string[];
    locationIds?: string[];
    propIds?: string[];
    entityIds?: string[];
  }>;
  summary: CreativeOutlineSummary;
  warnings?: string[];
  artifactPaths?: Record<string, string>;
}

export interface ScenePack {
  sceneId: string;
  sceneNumber: number;
  title?: string;
  summary?: string;
  contract?: Record<string, unknown>;
  stagingSequence?: Record<string, unknown>;
  dialogueBySpeaker?: Record<string, string[]>;
  positionBlockPlan?: Record<string, unknown>;
  artifactPaths?: Record<string, string>;
}

export interface OutlineSpokenLine {
  dialogueId?: string;
  speaker: string;
  text: string;
  line?: string;
  performanceDirection?: string;
}

export interface OutlineEventItem {
  chrId: string;
  eventId?: string;
  text: string;
  dialogue?: OutlineSpokenLine[];
}

export interface ScriptFrameItem {
  frameId: string;
  localFrame?: number;
  description?: string;
  actionSummary?: string;
  dialogue?: string;
  dialogueLines?: OutlineSpokenLine[];
  evtId?: string;
  chrId?: string;
  locationId?: string;
}

export interface ScriptProjectionScene {
  id?: string;
  sceneId: string;
  number: number;
  heading?: string;
  title?: string;
  location?: string;
  locationId?: string;
  frames: ScriptFrameItem[];
}

export interface SkeletonPlan {
  scenes: Scene[];
  totalScenes: number;
  estimatedDuration: number;
  markdown?: string;
  outlineSections?: OutlineSection[];
  outlineProjection?: { scenes: Scene[] };
  scriptProjection?: { scenes: ScriptProjectionScene[] };
  summary?: CreativeOutlineSummary;
  bible?: CreativeOutlineBible;
  scenePacks?: ScenePack[];
}

export interface OutlineFrame {
  localFrame: number;
  frameId?: string;
  beatId?: string;
  beatOrdinal?: number;
  isBeat?: boolean;
  candidateFrameIds?: string[];
  frameCount?: number;
  description?: string;
  camera?: string;
  shotTypeTag?: string;
  shotDescription?: string;
  actionSummary?: string;
  narrativeBeat?: string;
  backgroundVisualDescription?: string;
  sfxDescription?: string;
  atmosphericSoundDescription?: string;
  lighting?: string;
  emotion?: string;
  locationId?: string;
  sublocationId?: string;
  narrativeIds?: string[];
  narratives?: string[];
  castStates?: Array<{ entityId?: string; stateId?: string }>;
  propStates?: Array<{ entityId?: string; stateId?: string }>;
  cast?: string[];
  castVisible?: Record<string, unknown>[];
  castVariants?: Record<string, string>;
  props?: string[];
  propVisible?: Record<string, unknown>[];
  hasDialogue?: boolean;
  dialogue?: string;
  dialogueLines?: Record<string, unknown>[];
  blocking?: string;
  source?: string;
}

export interface OutlineSection {
  title: string;
  kind: 'summary' | 'beats' | 'cast' | 'locations' | 'props' | 'setting' | string;
  items: Record<string, unknown>[];
}

export interface Scene {
  id: string;
  number: number;
  heading: string;
  title?: string;
  description: string;
  summary?: string | null;
  synopsis?: string | null;
  location: string;
  locationId?: string;
  characters: string[];
  propsPresent?: string[];
  estimatedFrames: number;
  timeOfDay?: string | null;
  intExt?: string;
  entryConditions?: string | null;
  exitConditions?: string | null;
  continuityNotes?: string | null;
  /** Canonical v2 outline boundary and event summaries. Older projects may
   * omit these fields; the Outline projection then derives a faithful display
   * from the existing scene description/conditions without mutating source. */
  start?: string | null;
  events?: string[];
  eventItems?: OutlineEventItem[];
  end?: string | null;
  presentEntityIds?: string[];
  dialogueLines?: Array<{
    dialogueId?: string;
    speaker: string;
    text: string;
    performanceDirection?: string;
  }>;
  dialogueExcerpt?: {
    speaker: string;
    text: string;
    sourceSpanId?: string | null;
  } | null;
  scenePack?: ScenePack | null;
  frames?: OutlineFrame[];
}

export interface CastStateVariant {
  /** State tag (e.g. "wonderstruck", "wet", "wounded"). Never "base"; the
   * base composite is the cast member's primary `imageUrl`. */
  tag: string;
  ageTag?: string;
  stateTag?: string;
  description?: string | null;
  /** Resolved URL to the rendered variant image, or null when still
   * pending / skipped. */
  imageUrl?: string | null;
  /** Lower-bandwidth 9:16 derivative for cast cards and their state rail. */
  thumbnailUrl?: string | null;
  /** UI status:
   *   - `ready`   image generated and available
   *   - `pending` variant declared, waiting on generation (base composite
   *               IS available)
   *   - `skipped` base composite missing — variant can't generate
   *               (Phase 4 cast generation failed or hasn't run) */
  status: 'ready' | 'pending' | 'skipped';
  mediaPath?: string | null;
  /** Frame ID that first triggered this variant (the frame whose
   * `active_state_tag` matched). Optional — only set if the CC parser
   * or `_ensure_cast_state_variants_from_frames` populated it. */
  triggerFrame?: string | null;
}

export type LocationCardinalDirection = 'north' | 'east' | 'west' | 'south';

export interface LocationDirectionalCell {
  /** Cardinal facing of this dissected grid cell. Canonical emission
   * order from the backend is north, east, west, south. */
  direction: LocationCardinalDirection;
  /** Human-facing label burned into the panel (e.g. "North"). */
  label: string;
  /** Project-relative path to the dissected cell on disk
   * (locations/variants/{entityId}_{facing}.png). */
  relPath: string;
  /** Resolved (cloud-first) URL to the cell image, or null when the cell
   * has not been dissected yet. May point at a not-yet-existing file when
   * `available === false`. */
  imageUrl?: string | null;
  /** False when the canonical cell file does not yet exist on disk — the
   * UI renders a pending placeholder instead of a broken image. */
  available?: boolean;
}

export type LocationGridMode =
  | 'spatial_tour_2x3'
  | 'shot_spectrum_3x3'
  | 'cardinal_2x2';

export interface LocationGridMedia {
  relPath: string;
  imageUrl?: string | null;
  available?: boolean;
}

export interface LocationViewCell extends LocationGridMedia {
  key: string;
  label: string;
  column: number;
  row: number;
  shotScale?: 'wide' | 'mid' | 'close' | string | null;
  elevation?: 'high' | 'eye' | 'low' | string | null;
  cardinal?: LocationCardinalDirection | string | null;
}

export type LocationPhotoGridKind = 'exterior' | 'interior';

export interface LocationPhotoGridMedia extends LocationGridMedia {
  kind: LocationPhotoGridKind | string;
  label?: string;
}

export interface LocationGridArtifact {
  contractVersion: string;
  mode: LocationGridMode;
  status: 'pending' | 'partial' | 'degraded' | 'ready';
  columns: number;
  rows: number;
  /**
   * Runtime prefers optional spatial/Media3D build-ups. When true the Locations
   * tab can toggle into a spatial-previs-only view.
   */
  spatialPrevisEnabled?: boolean;
  /** Legacy composite slot (base plate and/or best photo-grid composite). */
  primary: LocationGridMedia;
  /** Dual photographic tour grids: exterior + interior (plan northstar). */
  grids?: {
    exterior?: LocationPhotoGridMedia;
    interior?: LocationPhotoGridMedia;
  };
  buildUp: LocationGridMedia & { kind: 'media3d_solid_lit' | string };
  cells: LocationViewCell[];
  provenance?: {
    relPath: string;
    available?: boolean;
    cutAt?: string | null;
    declaredCells?: string[];
  };
}

export interface Entity {
  id: string;
  type: EntityType;
  /** Variant-only: parent cast/location/prop entity id when the API emits
   * state variants as top-level rows. */
  parentId?: string;
  /** Variant-only: state tag when the API emits a state variant as a row. */
  tag?: string | null;
  name: string;
  description: string;
  storySummary?: string;
  imageUrl?: string;
  /** Exact API source before preview sizing; resolve only for the open viewer. */
  sourceImageUrl?: string;
  thumbnailUrl?: string;
  status: 'pending' | 'generating' | 'complete' | 'error' | 'ready' | 'skipped';
  /** Cast/prop declared state variants surfaced so the UI can show
   * placeholder cards before generation and resolved cards afterward. */
  stateVariants?: CastStateVariant[];
  /** Location-only: the four dissected cardinal cells (north, east, west,
   * south) surfaced per location AND per sub-location. Always 4 entries in
   * canonical order when present. */
  directionalCells?: LocationDirectionalCell[];
  /** Versioned location artifact bundle: 3D build-up, final composite, and
   * addressable 3x3 spectrum or legacy 2x2 cells. */
  locationGrid?: LocationGridArtifact;
  metadata?: Record<string, unknown>;
}

export interface CastMember extends Entity {
  type: 'cast';
  age?: number;
  /** Story Atom role (protagonist, extra, …) — card type line. */
  role?: string;
  /** Story Atom station — shell summary body. */
  station?: string;
  /** Story Atom gender — male / female / non binary. */
  gender?: string;
  /** key | extra | crowd */
  tier?: 'key' | 'extra' | 'crowd' | string;
  appearance?: string;
}

export interface Location extends Entity {
  type: 'location';
  setting?: string;
  timeOfDay?: string;
  /** The four dissected cardinal cells (north, east, west, south) for this
   * location or sub-location. Inherited shape from Entity. */
  directionalCells?: LocationDirectionalCell[];
  locationGrid?: LocationGridArtifact;
}

export interface Prop extends Entity {
  type: 'prop';
  significance?: string;
}

export type ProductionMediaStatus = 'planned' | 'generated' | 'examining' | 'awaiting_review'
  | 'repair_requested' | 'approval_recorded' | 'accepted';

export interface StoryboardFrame {
  id: string;
  sceneId: string;
  sequence: number;
  description: string;
  prompt?: string;
  shotDescription?: string;
  beatId?: string;
  locationId?: string;
  sublocationId?: string;
  castIds?: string[];
  propIds?: string[];
  dialogueIds?: string[];
  shotType: string;
  imageUrl?: string;
  /** Exact API source before preview sizing; resolve only for the open viewer. */
  sourceImageUrl?: string;
  thumbnailUrl?: string;
  status: 'pending' | 'generating' | 'complete' | 'approved';
  /** Generated media facts remain separate from export assembly state. */
  productionMediaStatus?: ProductionMediaStatus;
  /**
   * The authored Story Atom frame/panel node, whole: shot, view, focus,
   * staging, bearing, light, weather, sound, palette, motion phase, the
   * resolved `references` (who is in the shot and in which state) and the
   * packaged prompt the renderer is sent. Deliberately loose — a field Story
   * Atom adds later should reach the card without a type edit here.
   */
  storyAtom?: Record<string, unknown>;
}

export interface TimelineFrame {
  id: string;
  storyboardId: string;
  sceneId?: string;
  /** Stable semantic group for authored Story Atom frames. */
  beatId?: string;
  sublocationId?: string;
  sceneOrdinal?: number;
  beatOrdinal?: number;
  cameraRole?: string;
  cameraOrdinal?: number;
  isHero?: boolean;
  sequence: number;
  imageUrl?: string;
  thumbnailUrl?: string;
  videoUrl?: string;
  imagePath?: string | null;
  videoPath?: string | null;
  // Advisory Whisper verdict on a delivered clip (backend rule: the verifier
  // never fails a job). Present only when the clip was delivered with a warning.
  videoDialogueStatus?: string;
  videoDialogueWarning?: string;
  mediaShape?: 'image_frame' | string;
  videoShape?: 'single' | 'bundle' | string;
  videoPushId?: string;
  videoPushFrameIds?: string[];
  videoPushStartFrameId?: string;
  videoPushEndFrameId?: string;
  videoPushStartSequence?: number;
  videoPushEndSequence?: number;
  videoPushSpan?: number;
  videoPushIndex?: number;
  videoPushRole?: 'single' | 'start' | 'middle' | 'end' | string;
  videoPushDuration?: number;
  videoGenerationStatus?: 'pending' | 'rendering' | 'complete' | 'failed' | 'stale' | string;
  /** Authored graph details used to explain a planned clip before media exists. */
  storyAtom?: Record<string, unknown>;
  prompt: string;
  status: 'pending' | 'generating' | 'complete' | 'approved';
  productionMediaStatus?: ProductionMediaStatus;
  // Live per-frame QC state from /api/projects/:id/events?event=frame_qc_status
  qcStatus?: 'running' | 'pass' | 'corrected' | 'flagged' | 'skipped';
  duration: number; // 2-10 seconds
  dialogueId?: string; // Primary dialogue block (back-compat; first entry of dialogueIds)
  dialogueIds?: string[]; // Every DialogueBlock linked to this frame — used by the timeline overlay so multi-line frames render all their dialogues, not just the first
  trimStart?: number;
  trimEnd?: number;
  sourceFrameId?: string;
  isExpanded?: boolean;
}

export interface BeatFrameSet {
  beatId: string;
  sequence: number;
  sceneId?: string;
  sceneOrdinal?: number;
  beatOrdinal?: number;
  frameIds: string[];
  frames: TimelineFrame[];
  selectedFrameId: string | null;
  expectedFrameCount: number;
  readyFrameCount: number;
  boardApproved: boolean;
  ready: boolean;
}

export interface TimelineBeatSlot {
  beatId: string;
  sequence: number;
  frameIds: string[];
  selectedFrameId: string | null;
  ready: boolean;
}

export interface GraphCastFrameState {
  cast_id: string;
  frame_id: string;
  screen_position?: string | null;
  looking_at?: string | null;
  facing_direction?: string | null;
  eye_direction?: string | null;
  spatial_position?: string | null;
  emotion?: string | null;
  action?: string | null;
  position_block_token?: string | null;
}

export interface GraphPropFrameState {
  prop_id: string;
  frame_id: string;
  condition?: string | null;
  condition_detail?: string | null;
  holder_cast_id?: string | null;
  spatial_position?: string | null;
  visibility?: string | null;
  frame_role?: string | null;
  position_block_token?: string | null;
}

export interface GraphLocationFrameState {
  location_id: string;
  frame_id: string;
  condition_modifiers?: string[];
  atmosphere_override?: string | null;
  lighting_override?: string | null;
  damage_level?: string | null;
  position_block_token?: string | null;
}

export interface SceneGraphNode {
  scene_heading?: string | null;
  title?: string | null;
  emotional_arc?: string | null;
  location_id?: string | null;
  cast_present?: string[] | null;
  staging_plan?: Record<string, unknown> | null;
  [key: string]: unknown;
}

export interface FrameGraphNode {
  scene_id?: string | null;
  parent_beat_id?: string | null;
  narrative_beat?: string | null;
  source_text?: string | null;
  action_summary?: string | null;
  cast_visible?: Record<string, unknown>[] | null;
  cast_ids?: string[] | null;
  prop_visible?: Record<string, unknown>[] | null;
  prop_ids?: string[] | null;
  dialogue?: Record<string, unknown>[] | null;
  background_visual_description?: string | null;
  sfx_description?: string | null;
  atmospheric_sound_description?: string | null;
  shot_description?: string | null;
  lighting?: string | null;
  emotion?: string | null;
  [key: string]: unknown;
}

export interface DialogueGraphNode {
  [key: string]: unknown;
}

export interface FrameContext {
  frame: FrameGraphNode;
  scene: SceneGraphNode | null;
  dialogue: DialogueGraphNode[];
  castStates: GraphCastFrameState[];
  propStates: GraphPropFrameState[];
  locationStates: GraphLocationFrameState[];
}

export interface DialogueFrameSegment {
  frameId: string;
  text: string; // the chunk of the line captioned during this frame
  order: number; // 0 = first chunk of the line
}

export interface DialogueBlock {
  id: string;
  text: string; // full line — fallback when frameSegments is absent
  character: string;
  startFrame: number;
  endFrame: number;
  duration: number; // Required duration in seconds
  linkedFrameIds: string[]; // Frames this line is audible / visible on
  // When the line is long enough to span multiple frames, the parser
  // splits the caption into word chunks so the viewer sees the line
  // progress frame-by-frame. Empty / undefined means the line fits in
  // one frame and the UI should render `text` whole on its primary
  // frame.
  frameSegments?: DialogueFrameSegment[];
  primaryVisualFrameId?: string; // the lip-sync frame
  reactionFrameIds?: string[]; // frames audible but not lip-sync
}

export interface SelectedItem {
  type: 'cast' | 'location' | 'prop' | 'scene' | 'frame' | 'storyboard';
  id: string;
  name: string;
}

export interface AgentFocusItem {
  type: string;
  id: string;
  name: string;
  context?: string;
  editSectionType?: string;
  editEntityId?: string;
}

export interface TimelineSegment {
  id: string;
  frames: TimelineFrame[];
  dialogues: DialogueBlock[];
  startTime: number;
  endTime: number;
}

export interface AgentMessage {
  id: string;
  role: 'user' | 'agent' | 'system';
  content: string;
  timestamp: Date;
  mode?: 'suggest' | 'apply' | 'regenerate';
  checkpoint?: {
    gate: 'skeleton' | 'entity_review' | 'references' | 'script' | 'timeline' | 'video';
    actions: Array<'new_seed' | 'edit' | 'accept'>;
    resolved?: boolean;
    projectId?: string;
  };
  focusTarget?: AgentFocusItem;
  focusTargets?: AgentFocusItem[];
  attachments?: AgentMessageAttachment[];
  approvalPlan?: AgentApprovalPlan;
  settlement?: AgentJobTotal;
}

export interface AgentApprovalPlan {
  kind?: 'morpheus_approval_plan' | string;
  status?: 'pending' | string;
  task: string;
  title?: string;
  summary?: string;
  steps: string[];
  acceptLabel?: string;
  declineLabel?: string;
  reinstructLabel?: string;
  /**
   * Computed by `estimate_edit_cost` during planning, never written by the
   * model. Absent when the agent could not resolve a priceable target — the
   * card then says so rather than implying the edit is free.
   */
  cost?: AgentEditCost;
  /** Jobs vs LLM-rewrite split + expandable items. */
  form?: AgentAgreementForm;
}

export interface AgentAgreementItem {
  kind: string;
  id: string;
}

export interface AgentAgreementCharge {
  kind?: string;
  label: string;
  count?: number;
  credits_billed?: number;
  estimate?: boolean;
  will_be_charged?: boolean;
  display?: string;
  order?: string;
  counts?: Record<string, number>;
  note?: string;
  lines?: Array<{
    stage?: string;
    label?: string;
    count?: number;
    credits_billed?: number;
  }>;
}

export interface AgentAgreementForm {
  kind?: 'morpheus_agreement_form' | string;
  phase?: 'quote' | 'actual' | string;
  title?: string;
  agreement?: string;
  task?: string;
  items?: AgentAgreementItem[];
  charges?: {
    jobs?: AgentAgreementCharge;
    rewrites?: AgentAgreementCharge;
    display_total?: string;
    total_credits_billed?: number;
  };
}

export interface AgentJobTotal {
  kind?: 'morpheus_job_total' | string;
  phase?: 'actual' | string;
  media_credits?: number;
  llm_credits?: number;
  job_total?: number;
  order?: string;
  source?: string;
  display?: string;
}

export interface AgentEditCost {
  credits_billed?: number;
  credits_exact?: number;
  total_usd?: number;
  affected?: {
    entities?: string[];
    frames?: string[];
    clips?: string[];
    pages?: string[];
    deferred_frames?: string[];
    total_nodes?: number;
  };
  lines?: Array<{
    stage?: string;
    label?: string;
    count?: number;
    credits_billed?: number;
  }>;
}

export interface AgentMessageAttachment {
  type: 'frame' | 'cast' | 'location' | 'prop' | 'scene' | 'storyboard' | 'lighting' | 'blocking';
  id: string;
}

export interface WorkerSubStage {
  phase: string;
  stage: string;
  label: string;
  startedAt?: string;
}

export interface WorkerCurrentActivity {
  kind: string;
  id: string;
  action: string;
  model?: string;
  detail?: string;
  // Fan-out position from the marker's done/total keys. `done` counts items
  // already finished before this one (worker convention), so the item in
  // flight is done + 1. 0/0 when the marker carried no counter.
  done?: number;
  total?: number;
  startedAt?: string;
}

export interface WorkerLastCompleted {
  kind: string;
  id: string;
  status: string;
  path?: string;
  model?: string;
  durationMs?: number;
  errorType?: string;
  attempts?: number;
  completedAt?: string;
}

export interface WorkerArtifactProgress {
  phase: number;
  done: number;
  expected: number;
  fileCount?: number;
  bytes?: number;
  latestMtimeNs?: number;
}

// CONCURRENCY_ROADMAP F3 — structured counter emitted alongside the
// opaque `message` string. Rendered as "17/26 frames" next to the
// progress bar so the UI doesn't have to regex the message.
//
// Workflow ledger observability — the same `subProgress`
// slot now also carries terminal-state sentinels from the backend
// (kind="failure" when `morpheuswire_pipeline_jobs.status` is `error`
// and kind="stalled" when a running job hasn't posted an update in
// >60 s). These two kinds omit `done`/`expected` and carry their own
// shape — `WorkerActivity.tsx` narrows on `kind` before rendering.
export interface WorkerSubProgress {
  kind:
    | 'scenes_written'
    | 'frame_contracts'
    | 'reference_entities'
    | 'frames_composed'
    | 'clips_rendered'
    | 'failure'
    | 'paused'
    | 'stalled'
    // Frontend-only sentinel: the `/workers` poll itself failed, so we have
    // no queue state to report. NOT a failed pipeline job — see
    // `isStatusUnavailableWorker` in components/workerActivityState.ts.
    | 'status_unavailable'
    | string; // future-proof — allow unknown kinds to forward-compat
  done?: number;
  expected?: number;
  // Failure sentinel fields (kind === 'failure').
  retryable?: boolean;
  lastFailureMessage?: string;
  // Paused sentinel field (kind === 'paused') — user-cancel last message.
  lastMessage?: string;
  // Stalled sentinel field (kind === 'stalled').
  stalledForSeconds?: number;
}

export interface WorkerStatus {
  id: string;
  name: string;
  // `queued` means the job is waiting in the global worker queue — the
  // worker hasn't claimed it yet. UI renders a "Waiting in queue"
  // placeholder (with queue position) instead of a progress bar, so a
  // queued job doesn't mislead the user into thinking work is happening.
  // 'paused' = user-initiated stop (cancel_requested). Distinct from
  // 'error' which is a real failure. The UI renders paused in yellow
  // with a Resume CTA; error is red with Retry.
  status: 'queued' | 'idle' | 'running' | 'complete' | 'error' | 'paused';
  progress: number;
  message: string;
  targetPhase?: number;
  activePhase?: number | null;
  cancellable?: boolean;
  // Populated by the backend from pipeline [SUBSTAGE]/[ACTIVITY]/[CHECKPOINT]
  // markers. null means the worker has not seen a relevant marker yet \u2014 the
  // UI should fall back to `message` in that case.
  subStage?: WorkerSubStage | null;
  currentActivity?: WorkerCurrentActivity | null;
  lastCompleted?: WorkerLastCompleted | null;
  completedCount?: number;
  failedCount?: number;
  // Durable filesystem/graph evidence used when a provider call emits no
  // marker. This is independent from the worker heartbeat and helps the UI
  // distinguish live artifact progress from a merely alive process.
  artifactProgress?: WorkerArtifactProgress | null;
  phaseStartedAt?: string | null;
  // F3: structured {kind, done, expected} counter for enumerable
  // phases. Null for non-enumerable phases (verify, export).
  subProgress?: WorkerSubProgress | null;
  // F6: linear-projection ETA in seconds from phase start. Null when
  // not enumerable or too early to project. Frontend formats via
  // Intl.RelativeTimeFormat.
  etaSeconds?: number | null;
  // F8: ISO-8601 timestamp of the latest backend heartbeat for active
  // worker rows. The UI only renders staleness copy for running/idle
  // rows; terminal complete/error rows can be historical without
  // meaning the live progress feed is stalled.
  statusAsOf?: string | null;
  // Position in the global worker queue. 0 means a worker slot is open
  // and the row is waiting for the next claim poll; 1 means "next up".
  // Populated only when status === 'queued'; null / undefined otherwise.
  queuePosition?: number | null;
  // Deployment comparison fields. Local parity workers are named local-...
  // with origin "local-dev"; Railway/default workers use "deploy" unless
  // the service overrides MORPHEUSWIRE_WORKER_ORIGIN.
  workerName?: string | null;
  workerOrigin?: string | null;
  // Operator wait reason from the worker (stale_revision, sidecar_preflight, …).
  // When set, the UI prefers message over generic "slot available" copy.
  waitReason?: string | null;
  /**
   * Failure bucket the worker classified this into, present only on error.
   * `unknown` means no marker matched and a person has to read the excerpt.
   */
  failureCause?: string | null;
  failureOwner?: 'story_atom' | 'morpheus' | 'provider' | 'account' | null;
  /**
   * Redacted, capped tail of the failing subprocess. Written by the worker on
   * `unknown` failures precisely so a human can diagnose one without a live
   * reproduction, and served only for a job that actually failed. Absent for
   * classified failures, which already have typed copy.
   */
  failureExcerpt?: string | null;
  expectedAuthoringRevision?: string | null;
  retryTargetsRevision?: string | null;
  currentAuthoringRevision?: string | null;
  revisionState?: 'current' | 'stale' | 'missing' | 'unavailable' | 'unbound' | string | null;
  replanRequired?: boolean;
  resolutionAction?: string | null;
  /** Safe target slug for an owned media-style mutation; never a lease capability. */
  targetMediaStyle?: string | null;
  blockedByJobKey?: string | null;
  projectFenceExpiresAt?: string | null;
  /** Orthogonal typed transport/readiness state; preferred over message text. */
  execution?: ExecutionState | null;
  /** Exact missing/failed media ids this retry can execute. */
  retryTargets?: string[] | null;
  failedItems?: Array<{
    id: string;
    kind?: string;
    status?: string;
    errorType?: string;
    /** Stable machine reason; primary UI must not branch on errorType prose. */
    reasonCode?: string;
    displayMessage?: string;
  }> | null;
}

export interface CreativityLevelDefinition {
  level: CreativityLevel;
  name: string;
  description: string;
  freedoms: string[];
  constraints: string[];
}

export interface VideoExport {
  id: string;
  url: string;
  format: string;
  resolution: string;
  duration: number;
  createdAt: Date;
}

export interface WorkspaceReports {
  projectReport?: string | null;
  videoPromptProjection?: string | null;
  finalExport?: string | null;
  comicPagesZip?: string | null;
  comicPdf?: string | null;
  projectCover?: string | null;
  projectCoverSummary?: string | null;
  projectCoverMeta?: string | null;
  greenlightReport?: string | null;
  uiPhaseReport?: string | null;
  dialogueCoverage?: DialogueCoverageReport | null;
}

/**
 * Story Atom's hop-by-hop count of the spoken lines that survived authoring.
 *
 * A dropped line leaves no trace in the artifact — a silent panel and a panel
 * that lost its balloon are the same picture — so this count is the only thing
 * that can say it happened. `losses` carries one sentence per hop that lost or
 * duplicated lines, already severity-prefixed by the vendor.
 */
export interface DialogueCoverageLine {
  id: string;
  parentId?: string;
  speaker: string;
  text: string;
  clipId?: string;
  // Before packaging: the scene whose chronological span will carry the line into a clip.
  sceneId?: string;
}

/**
 * Where every authored spoken line stands (pipeline/storyatom/dialogue_coverage.py):
 * `authored` performable lines, `spoken` placed at `stage` ("frames" before video
 * packaging, "clips" after), the `missing` ones nothing delivers, and `carried`
 * lines a clip speaks off-screen because no frame delivered them.
 */
export interface DialogueCoverageReport {
  losses: string[];
  lost: number;
  stage: string;
  phase: string;
  url?: string | null;
  authored?: number;
  spoken?: number;
  missing?: DialogueCoverageLine[];
  carried?: DialogueCoverageLine[];
  frameByLine?: Record<string, string>;
  clipByLine?: Record<string, string>;
}

// GET /api/projects/:id/output — Stage 6 read model (web/workspace_output.py).
// Every item an active scope can produce is listed; `available`/`url` reflect
// on-disk truth so pending deliverables render without inventing downloads.
export interface WorkspaceOutputItem {
  id: string;
  // `reference` is the material every project has regardless of scope — the
  // script, the Story Atom wiki, the bible's rendered entity media.
  form: 'video' | 'comic' | 'images' | 'reference';
  scope: ProjectScope | null;
  kind: 'video' | 'archive' | 'document';
  label: string;
  description: string;
  available: boolean;
  url: string | null;
  count?: number | null;
  error?: string | null;
}

export interface WorkspaceOutput {
  projectId: string;
  scopes: ProjectScope[];
  outputs: WorkspaceOutputItem[];
}

export interface WorkflowState {
  approvals: Record<string, string>;
  changeRequests: Array<{
    gate: string;
    feedback: string;
    timestamp: string;
  }>;
  pipelineInvalidations?: Record<string, {
    phase: number;
    dirtyAt: string;
    reason: string;
    source: string;
    subjectType: string;
    subjectId: string;
  }>;
}

// Surfaced by workspace_api.derive_pipeline_blocked when a phase exits with
// `manifest.phases.phase_N.status === "blocked"` (explicit block_phase) OR
// when phase_N is "complete" but the artifact floor (allClipsReady /
// allComposedFramesReady) is unmet (older projects that ran before the
// explicit guards landed). Lets the UI render an actionable
// "Phase X blocked: <reason>" banner instead of parking on a stale RENDERING
// pill — the symptom behind the live "FEED STALLED" report on Frame Budget
// Test (2026-04-27, 192 video clips failed but project status held at
// generating_video).
export interface PipelineBlockedRecord {
  phase: number;
  phaseLabel: string;
  reason: string;
  blockedAt?: string | null;
  details?: Record<string, unknown> | null;
  // "manifest" — block_phase wrote phase_N.status='blocked' explicitly.
  // "inferred_from_artifacts" — phase=complete + artifacts missing; older
  // projects that pre-date the explicit guards.
  source?: 'manifest' | 'inferred_from_artifacts';
  execution?: ExecutionState | null;
}

// AUDIT-2 follow-up: surfaces stale-schema state so the studio can render
// an Update notification when era + cultural_grounding (or future schema
// additions) exist in outline_skeleton.md but haven't been lifted onto the
// structured graph nodes. The user has no shell access — the Update button
// hits POST /api/projects/{id}/schema/refresh to apply server-side.
export interface SchemaUpdateRecord {
  stale: boolean;
  kinds?: string[];
  counts?: { cast?: number; locations?: number; props?: number };
  summary?: string;
}

export interface WorkflowObservabilityHealth {
  score: number;
  grade: string;
  status: 'healthy' | 'attention' | 'unstable' | 'critical' | 'unavailable' | string;
  critical: number;
  warning: number;
  info: number;
}

export interface WorkflowObservabilityStage {
  stageRunId?: string | null;
  stageKey: string;
  phaseNumber: number;
  label: string;
  status: string;
  startedAt?: string | null;
  finishedAt?: string | null;
  durationSeconds?: number | null;
  inputArtifactCount?: number;
  outputArtifactCount?: number;
  issues?: string[];
  errorType?: string | null;
  errorMessage?: string | null;
  skipReason?: string | null;
}

export interface WorkflowObservabilityAnomaly {
  anomalyId: string;
  detectedAt: string;
  severity: 'critical' | 'warning' | 'info' | string;
  code: string;
  title: string;
  message: string;
  stageRunId?: string | null;
  evidence?: Record<string, unknown>;
}

export interface WorkflowObservabilityArtifact {
  artifactId: string;
  stageKey: string;
  role: string;
  relPath: string;
  artifactKind: string;
  contentSha256?: string | null;
  hashState?: string;
  sizeBytes: number;
  modifiedAt?: string | null;
  existsNow: boolean;
}

export interface Native3dHandoffAudit {
  ready: boolean;
  frames?: {
    total?: number;
    with_act_frame?: number;
    with_spatial_grounding?: number;
    with_placements?: number;
    with_cameras?: number;
  };
  camera_facing?: { mismatch_count?: number };
  locations?: { missing_world_constructs?: string[] };
  image_prompts?: { found?: number; with_native_previs?: number; missing_native_previs?: string[] };
  lineage_errors?: string[];
}

export interface WorkflowObservabilityReport {
  schemaVersion: string;
  generatedAt?: string | null;
  projectId: string;
  recording: {
    enabled: boolean;
    mode: string;
    configuredMode?: string;
    claimAuthority: string;
    databasePath?: string;
    reportJsonPath?: string;
    reportMarkdownPath?: string;
  };
  health: WorkflowObservabilityHealth;
  run?: {
    runId?: string;
    status?: string;
    startedAt?: string;
    finishedAt?: string | null;
    durationSeconds?: number | null;
    startPhase?: number | null;
    endPhase?: number | null;
    onlyPhase?: number | null;
    errorType?: string | null;
    errorMessage?: string | null;
  } | null;
  counts: {
    stages?: number;
    completedStages?: number;
    workItems?: number;
    attempts?: number;
    failedAttempts?: number;
    artifacts?: number;
    artifactsReturned?: number;
    artifactBytes?: number;
    edges?: number;
    events?: number;
    anomalies?: number;
  };
  stages: WorkflowObservabilityStage[];
  anomalies: WorkflowObservabilityAnomaly[];
  artifacts: WorkflowObservabilityArtifact[];
  native3d?: Native3dHandoffAudit | null;
  storyAtomExecution?: {
    currentAuthoringRevision?: string | null;
    summary: {
      decisions: number;
      aligned: number;
      mismatched: number;
      unknown: number;
    };
    decisions: Array<{
      itemId: string;
      packageId: string;
      packageKind?: string | null;
      status: string;
      readiness: string;
      reasonCode?: string | null;
      displayMessage: string;
      selectedLane?: string | null;
      artifactAliasOf?: string | null;
      authoritative?: boolean;
      jobKey?: string | null;
      runId?: string | null;
      retryId?: string | null;
      revisions: RevisionAlignment;
      fingerprints?: { package?: string | null; references?: string | null };
      timestamps?: Record<string, string | null | undefined>;
      source?: string;
    }>;
    events?: Array<Record<string, unknown>>;
  } | null;
  analytics?: Record<string, unknown>;
  events?: {
    ledger?: Array<Record<string, unknown>>;
    telemetry?: Array<Record<string, unknown>>;
  };
  links?: { json?: string; markdown?: string };
}

/** One spoken line already assigned to a chronicle moment via ``dlg_``. */
export interface OutlineDialogueLine {
  id: string;
  text: string;
  speaker: string;
}

/** One chronicle moment — the readable line Story Atom already wrote. */
export interface OutlineMoment {
  id: string;
  line: string;
  lane: string;
  grain: string;
  participants: string[];
  lane_seq: number | null;
  dialogue?: string[];
  dialogueLines?: OutlineDialogueLine[];
}

export interface OutlineNarrative {
  id: string;
  title: string;
  spine: string;
  resolution: string;
}

export interface OutlineTheme {
  id: string;
  name: string;
  statement: string;
}

/**
 * Outline sockets: UI elements pointed at Story Atom graph fields.
 *
 * `values` is keyed by socket id (`outline.synopsis.premise`). `unresolved`
 * names the sockets that found nothing — reported so a missing field shows as
 * a named gap instead of a surface that silently shrinks.
 */
export interface OutlineSockets {
  surface: string;
  values: Record<string, unknown>;
  labels: Record<string, string>;
  unresolved: string[];
  ready: boolean;
}

/**
 * A socket surface: UI elements pointed at Story Atom graph fields.
 *
 * `values` is keyed by socket id. `unresolved` names sockets that found
 * nothing, so a missing field shows as a named gap rather than a surface that
 * silently shrinks.
 */
export interface SocketSurface {
  surface: string;
  values: Record<string, unknown>;
  labels: Record<string, string>;
  unresolved: string[];
  ready: boolean;
}

/** One Story Atom packet row: cid plus authored strings. Never reconstructed. */
export interface StoryAtomPacketRecord {
  cid?: string;
  kind?: string;
  missing?: boolean;
  replaces?: string;
  strings?: Record<string, unknown>;
  progression?: Array<{ from_chr?: string; to_chr?: string; text?: string }>;
  [key: string]: unknown;
}

export interface StoryAtomPacketGap {
  cid?: string;
  what?: string;
}

export interface OutlinePackageEvent {
  cid?: string;
  chr?: StoryAtomPacketRecord;
  dialogue?: StoryAtomPacketRecord[];
  motion?: StoryAtomPacketRecord[];
  bodies?: StoryAtomPacketRecord[];
  props?: StoryAtomPacketRecord[];
  places?: StoryAtomPacketRecord[];
  gaps?: StoryAtomPacketGap[];
}

/** Wave-3.5 `graph/outline_package.json` as the snapshot already loaded it. */
export interface OutlinePackageLane {
  cid?: string;
  name?: string;
  relation?: string;
}

export interface OutlinePackageSnapshot {
  available: boolean;
  format?: string;
  wave?: string | number;
  path?: string;
  text?: string;
  synopsis?: StoryAtomPacketRecord[];
  arcs?: StoryAtomPacketRecord[];
  events?: OutlinePackageEvent[];
  /** Authored `lane_` nodes: the timelines the chronicle events name. */
  lanes?: OutlinePackageLane[];
  gaps?: StoryAtomPacketGap[];
}

export interface ScriptsPackageFrame {
  cid?: string;
  kind?: string;
  picture?: StoryAtomPacketRecord;
  dialogue?: StoryAtomPacketRecord[];
  motion?: StoryAtomPacketRecord[];
  staging?: string;
  marks?: StoryAtomPacketRecord[];
  bearing?: Record<string, unknown>;
  bodies?: StoryAtomPacketRecord[];
  extras?: StoryAtomPacketRecord[];
  props?: StoryAtomPacketRecord[];
  places?: StoryAtomPacketRecord[];
  light?: Record<string, unknown>;
  weather?: Record<string, unknown>;
  sound?: Record<string, unknown>;
  gaps?: StoryAtomPacketGap[];
}

export interface ScriptsPackageContainer {
  cid?: string;
  kind?: string;
  strings?: Record<string, unknown>;
  frames?: ScriptsPackageFrame[];
  gaps?: StoryAtomPacketGap[];
}

/** Wave-7 `graph/scripts_package.json` as the snapshot already loaded it. */
export interface ScriptsPackageSnapshot {
  available: boolean;
  format?: string;
  wave?: string | number;
  path?: string;
  text?: string;
  synopsis?: StoryAtomPacketRecord[];
  arcs?: StoryAtomPacketRecord[];
  containers?: ScriptsPackageContainer[];
  orphans?: ScriptsPackageFrame[];
  gaps?: StoryAtomPacketGap[];
}

export interface ProjectDocumentEvent {
  id: string;
  sequence: number;
  title: string;
  dialogue: { id: string; speaker: string; text: string; parenthetical?: string }[];
  action: string[];
  participants: string[];
  locations: string[];
  props: string[];
  characterVariants?: { castId: string; variantId: string; variantType: 'age' | 'state'; label: string }[];
  propModes?: { propId: string; modeId: string; label: string }[];
  production: string[];
  refining: boolean;
  state: 'partial' | 'ready' | 'failed';
  dialogueState: 'missing' | 'generating' | 'ready' | 'not_applicable';
  sourceIds: string[];
  frameIds: string[];
}

export interface ProjectDocument {
  version: 1;
  projectId: string;
  revision?: string;
  commitSequence?: number;
  storeRevision?: number;
  completedCallCount?: number;
  commitReceipt?: { sequence: number; runId: string; agent: string; wave: string; acceptedArtifact: string } | null;
  dialogueExtraction?: { sequence: number; state: string; needsAttention: boolean };
  events: ProjectDocumentEvent[];
  diagnostics: { code: string; sourceId: string }[];
}

export interface WorkspaceSnapshot {
  /** The durable approval revision and exact evidence visible for each review gate. */
  approvalAuthority?: {
    approvalRevision: number;
    gates: Record<string, {
      evidence: {
        source_assets?: Array<Record<string, unknown>>;
        review_assets?: Array<Record<string, unknown>>;
        producer_jobs?: Array<Record<string, unknown>>;
        [key: string]: unknown;
      };
    }>;
  } | null;
  projectDocument?: ProjectDocument | null;
  project: Project;
  creativeConcept: CreativeConcept;
  skeletonPlan: SkeletonPlan;
  outlineSockets?: OutlineSockets | null;
  /**
   * Who each entity IS, from Story Atom. What has been RENDERED of them stays
   * on `entities` — Story Atom mints media per picture, never per entity, so
   * image paths and render status have no socket and never will.
   */
  entitySockets?: SocketSurface | null;
  /** Script surface sockets (scenes, beats, movements, dialogue) from Story Atom. */
  scriptSockets?: SocketSurface | null;
  /** Media leaves (frame_/panel_/image_/video_) from Story Atom wave 8+. */
  mediaSockets?: SocketSurface | null;
  /** Wave-3.5 outline packet. Outline tab shows these fields, not a rewrite. */
  outlinePackage?: OutlinePackageSnapshot | null;
  /** Wave-7 scripts/frames packet. Script gate shows these fields, then stills. */
  scriptsPackage?: ScriptsPackageSnapshot | null;
  scriptText: string;
  entities: Entity[];
  storyboardFrames: StoryboardFrame[];
  timelineFrames: TimelineFrame[];
  // The comic scope's render output. Optional because only a comic-active
  // project has any; the store already read it off the snapshot, but the type
  // never declared it, so nothing caught normalizeWorkspace dropping it.
  comicPages?: ComicPage[];
  beatFrameSets?: BeatFrameSet[];
  timelineBeatSlots?: TimelineBeatSlot[];
  dialogueBlocks: DialogueBlock[];
  workers: WorkerStatus[];
  messages: AgentMessage[];
  workflow?: WorkflowState;
  recovery?: WorkspaceRecovery | null;
  progression?: {
    authority?: string[];
    authoringRevision?: string | null;
    revisionSource?: string | null;
    packageNative?: boolean;
    readable?: boolean;
    machineState?: string | null;
    nextOperation?: string | null;
    nextStage?: string | null;
    workspaceStatus?: string | null;
    progress?: number;
    stages?: Array<Record<string, unknown>>;
    operations?: Array<Record<string, unknown>>;
    diagnostic?: ExecutionState['diagnostic'];
    consumed?: Record<string, unknown>;
  } | null;
  executionState?: ExecutionState | null;
  pipelineBlocked?: PipelineBlockedRecord | null;
  schemaUpdate?: SchemaUpdateRecord | null;
  reports?: WorkspaceReports;
}

export interface User {
  id: string;
  name: string;
  email: string;
  avatar?: string;
}
