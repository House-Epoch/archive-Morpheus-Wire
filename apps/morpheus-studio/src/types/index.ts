// Morpheus Studio Types

export type ProjectStatus = 
  | 'draft'
  | 'onboarding'
  | 'skeleton_review'
  | 'generating_assets'
  | 'entity_review'
  | 'generating_references'
  | 'reference_review'
  | 'generating_frames'
  | 'timeline_review'
  | 'generating_video'
  | 'complete';

export type CreativityLevel = 'strict' | 'balanced' | 'creative' | 'unbounded';

/** Onboarding project format. Only `film` is live; others are UI placeholders. */
export type ProjectType = 'film' | 'music_video' | 'comic' | 'trailer';

export const PROJECT_TYPES: {
  id: ProjectType;
  label: string;
  enabled: boolean;
  comingSoon?: boolean;
}[] = [
  { id: 'film', label: 'Film', enabled: true },
  { id: 'music_video', label: 'Music video', enabled: false, comingSoon: true },
  { id: 'comic', label: 'Comic', enabled: false, comingSoon: true },
  { id: 'trailer', label: 'Trailer', enabled: false, comingSoon: true },
];

export type EntityType = 'cast' | 'cast_variant' | 'location' | 'prop';

export type TabType = 'outline' | 'script' | 'cast' | 'locations' | 'props' | 'storyboard' | 'video';

export type GenerationMode = 'guided' | 'assisted' | 'open';

export type MediaView = 'prompt' | 'image' | 'video';

export type VisualReferenceType = '' | 'cast' | 'location' | 'prop' | 'aesthetic';

export type MediaStyle = 
  | 'new_digital_anime'
  | 'live_retro_grain'
  | 'chiaroscuro_live'
  | 'chiaroscuro_3d'
  | 'chiaroscuro_anime'
  | 'black_ink_anime'
  | 'live_soft_light'
  | 'live_clear';

export const MEDIA_STYLES: { id: MediaStyle; name: string; description: string; thumbnailUrl?: string }[] = [
  { id: 'new_digital_anime', name: 'New Digital Anime', description: 'High-fidelity polished anime rendering with clean linework and gradient shading.', thumbnailUrl: '/media-styles/new_digital_anime.jpg' },
  { id: 'live_retro_grain', name: 'Live Retro Grain', description: 'Warm live-action analog film emulation with fine grain and nostalgic studio softness.', thumbnailUrl: '/media-styles/live_retro_grain.jpg' },
  { id: 'chiaroscuro_live', name: 'Chiaroscuro Live', description: 'Moody live-action lighting with practical glow, deep shadows, and rich cinematic contrast.', thumbnailUrl: '/media-styles/chiaroscuro_live.jpg' },
  { id: 'chiaroscuro_3d', name: 'Chiaroscuro 3D', description: 'High-contrast 3D rendered worlds with dramatic light falloff and stylized night atmospheres.', thumbnailUrl: '/media-styles/chiaroscuro_3d.jpg' },
  { id: 'chiaroscuro_anime', name: 'Chiaroscuro Anime', description: 'Anime rendering pushed into dramatic warm-vs-cool contrast and shadow-heavy compositions.', thumbnailUrl: '/media-styles/chiaroscuro_anime.jpg' },
  { id: 'black_ink_anime', name: 'Black Ink Anime', description: 'Gritty cel-shaded animation with thick ink lines, stark blacks, and retro broadcast texture.', thumbnailUrl: '/media-styles/black_ink_anime.jpg' },
  { id: 'live_soft_light', name: 'Live Soft Light', description: 'Bright live-action softness with pastel warmth, shallow depth, and polished nostalgic film tone.', thumbnailUrl: '/media-styles/live_soft_light.jpg' },
  { id: 'live_clear', name: 'Live Clear', description: 'Sharp modern live-action clarity with hard directional light and clean digital precision.', thumbnailUrl: '/media-styles/live_clear.jpg' },
];

/** G-H2 fine-grained pipeline step (old clients ignore). */
export interface PipelineSubstep {
  step_type?: string;
  stepType?: string;
  status?: 'pending' | 'running' | 'complete' | 'skipped' | string;
  phase?: number;
  label?: string;
}

export interface Project {
  id: string;
  ulid?: string | null;
  name: string;
  description: string;
  status: ProjectStatus;
  createdAt: Date;
  updatedAt: Date;
  lastOpenedAt?: Date | null;
  creativityLevel: CreativityLevel;
  generationMode: GenerationMode;
  progress: number;
  /** G-H2: fine-grained step_type statuses (optional). */
  substeps?: PipelineSubstep[];
  coverImageUrl?: string | null;
  coverSummary?: string | null;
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

/** Q4 — whole-piece narrative spine on the outline gate. */
export interface StorySpine {
  logline?: string;
  arc?: string[];
  throughline?: string;
}

/** Q4 — advisory narrative / wardrobe finding (never blocks the pipeline). */
export interface NarrativeFinding {
  id?: string;
  kind?: string;
  severity?: 'info' | 'advisory' | 'warning' | string;
  message?: string;
  beatId?: string;
  fromBeatId?: string;
  toBeatId?: string;
  exitState?: string;
  entryState?: string;
  castId?: string;
  advisory?: boolean;
  noop?: boolean;
}

/** G-H1 — act_frame POV/plan preview on a camera leaf. */
export interface ActFramePreview {
  status?: string;
  povPath?: string;
  planPath?: string;
  actFramePath?: string;
  storageKey?: string;
  hasPovPreview?: boolean;
}

/** G-H1 Gate A status on a scene node. */
export interface GateAStatus {
  status?: 'pending' | 'approved' | string;
  approvedAt?: string | null;
  mapcogScopeStatus?: string;
  mapcogScopeRef?: string;
  warnings?: string[];
  autoS0?: boolean;
}

/** G-H1 Gate B full-graph status. */
export interface GateBStatus {
  status?: 'pending' | 'approved' | 'skipped_spatial' | string;
  approvedAt?: string | null;
  worldVersion?: string | null;
  spatialMode?: string;
  warnings?: string[];
  label?: string;
}

/** G-H1 camera (frame) leaf in outline tree. */
export interface OutlineTreeCamera {
  id: string;
  kind?: 'camera' | string;
  frameId?: string;
  localFrame?: number;
  rank?: number;
  /** G-M2: primary video camera for the beat */
  isHeroCamera?: boolean;
  includeInVideo?: boolean;
  title?: string;
  description?: string;
  shotType?: string;
  cameraFacing?: string;
  sceneId?: string;
  parentBeatId?: string;
  actFrame?: ActFramePreview;
}

/** G-H1 beat under a scene (virtual on v1 dual-read). */
export interface OutlineTreeBeat {
  id: string;
  kind?: 'beat' | string;
  beatId?: string;
  number?: number;
  title?: string;
  virtual?: boolean;
  parentSceneId?: string;
  beatIntent?: string;
  entryState?: string;
  exitState?: string;
  /** Script-facing prose: best primary body for the beat card. */
  whatHappens?: string;
  line?: string;
  /** Longer source/prose span when whatHappens is a thin heading. */
  proseSpan?: string;
  dialogueGist?: Array<Record<string, unknown> | string>;
  timeOfDay?: string | null;
  locationId?: string;
  castPresent?: string[];
  propsPresent?: string[];
  cameraCount?: number;
  cameras?: OutlineTreeCamera[];
}

/** G-H1 scene node with Gate A control. */
export interface OutlineTreeScene {
  id: string;
  kind?: 'scene' | string;
  sceneId?: string;
  number?: number;
  title?: string;
  sceneIntent?: string;
  entryState?: string;
  exitState?: string;
  whatHappens?: string;
  timeOfDay?: string | null;
  locationId?: string;
  castPresent?: string[];
  propsPresent?: string[];
  beatCount?: number;
  cameraCount?: number;
  gateA?: GateAStatus;
  beats?: OutlineTreeBeat[];
}

/**
 * G-H1 Studio tree: Scenes → Beats → Cameras.
 * Always three levels (v1 uses a virtual primary beat per scene).
 */
export interface OutlineTree {
  graphSchemaVersion?: number;
  levels?: string[];
  sceneCount?: number;
  beatCount?: number;
  cameraCount?: number;
  scenes?: OutlineTreeScene[];
  gateB?: GateBStatus;
  hasThreeLevels?: boolean;
  error?: string;
}

export interface SkeletonPlan {
  scenes: Scene[];
  totalScenes: number;
  estimatedDuration: number;
  markdown?: string;
  outlineSections?: OutlineSection[];
  summary?: CreativeOutlineSummary;
  bible?: CreativeOutlineBible;
  scenePacks?: ScenePack[];
  /** Q4 outline gate: story spine + advisory findings */
  storySpine?: StorySpine | null;
  narrativeFindings?: NarrativeFinding[];
  wardrobeFindings?: NarrativeFinding[];
  narrativeAdvisoryCount?: number;
  narrativeGateBlocking?: boolean;
  /** G-H1 ontology tree + Gate A/B */
  outlineTree?: OutlineTree | null;
  spatialGates?: {
    gateB?: GateBStatus;
    levels?: string[];
  };
}

export interface OutlineFrame {
  localFrame: number;
  frameId?: string;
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
  location: string;
  locationId?: string;
  characters: string[];
  propsPresent?: string[];
  estimatedFrames: number;
  timeOfDay?: string | null;
  intExt?: string;
  entryConditions?: string | null;
  exitConditions?: string | null;
  /** Q4 aliases for entry/exit narrative fields */
  entryState?: string | null;
  exitState?: string | null;
  beatIntent?: string | null;
  continuityNotes?: string | null;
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
  thumbnailUrl?: string;
  status: 'pending' | 'generating' | 'complete' | 'error' | 'ready' | 'skipped';
  /** Cast/prop declared state variants surfaced so the UI can show
   * placeholder cards before generation and resolved cards afterward. */
  stateVariants?: CastStateVariant[];
  /** Location-only: the four dissected cardinal cells (north, east, west,
   * south) surfaced per location AND per sub-location. Always 4 entries in
   * canonical order when present. */
  directionalCells?: LocationDirectionalCell[];
  metadata?: Record<string, unknown>;
}

export interface CastMember extends Entity {
  type: 'cast';
  age?: number;
  role?: string;
  appearance?: string;
}

export interface Location extends Entity {
  type: 'location';
  setting?: string;
  timeOfDay?: string;
  /** The four dissected cardinal cells (north, east, west, south) for this
   * location or sub-location. Inherited shape from Entity. */
  directionalCells?: LocationDirectionalCell[];
}

export interface Prop extends Entity {
  type: 'prop';
  significance?: string;
}

export interface StoryboardFrame {
  id: string;
  sceneId: string;
  sequence: number;
  description: string;
  shotType: string;
  imageUrl?: string;
  thumbnailUrl?: string;
  status: 'pending' | 'generating' | 'complete' | 'approved';
}

export interface TimelineFrame {
  id: string;
  storyboardId: string;
  sceneId?: string;
  sequence: number;
  imageUrl?: string;
  thumbnailUrl?: string;
  videoUrl?: string;
  imagePath?: string | null;
  videoPath?: string | null;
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
  prompt: string;
  status: 'pending' | 'generating' | 'complete' | 'approved';
  // Live per-frame QC state from /api/projects/:id/events?event=frame_qc_status
  qcStatus?: 'running' | 'pass' | 'corrected' | 'flagged' | 'skipped';
  duration: number; // 2-15 seconds
  dialogueId?: string; // Primary dialogue block (back-compat; first entry of dialogueIds)
  dialogueIds?: string[]; // Every DialogueBlock linked to this frame — used by the timeline overlay so multi-line frames render all their dialogues, not just the first
  trimStart?: number;
  trimEnd?: number;
  sourceFrameId?: string;
  isExpanded?: boolean;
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
    gate: 'skeleton' | 'entity_review' | 'references' | 'timeline' | 'video';
    actions: Array<'new_seed' | 'edit' | 'accept'>;
    resolved?: boolean;
    projectId?: string;
  };
  focusTarget?: AgentFocusItem;
  focusTargets?: AgentFocusItem[];
  attachments?: AgentMessageAttachment[];
  approvalPlan?: AgentApprovalPlan;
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

// CONCURRENCY_ROADMAP F3 — structured counter emitted alongside the
// opaque `message` string. Rendered as "17/26 frames" next to the
// progress bar so the UI doesn't have to regex the message.
//
// graph_state_persistence 2026-04-23 Fix 1 — the same `subProgress`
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
  projectCover?: string | null;
  projectCoverSummary?: string | null;
  projectCoverMeta?: string | null;
  greenlightReport?: string | null;
  uiPhaseReport?: string | null;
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

export interface WorkspaceSnapshot {
  project: Project;
  creativeConcept: CreativeConcept;
  skeletonPlan: SkeletonPlan;
  scriptText: string;
  entities: Entity[];
  storyboardFrames: StoryboardFrame[];
  timelineFrames: TimelineFrame[];
  dialogueBlocks: DialogueBlock[];
  workers: WorkerStatus[];
  messages: AgentMessage[];
  workflow?: WorkflowState;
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
