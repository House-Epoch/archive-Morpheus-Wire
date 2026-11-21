/**
 * New Types for Lucid Lines Master Spec Operations
 * 
 * These types support the redesigned frontend architecture including:
 * - Beat system with 5 operators (ACTION, DIALOGUE, SETTING, RELATION, STATE)
 * - Thread engine with user-created narrative threads
 * - Ask Actor system (sidebar chat + inline opinion)
 * - Chronograph with drag-drop scene management
 * - Character profiles with 3-page structure
 * - Board system (Draft + Production)
 */

// ═══════════════════════════════════════════════════════════════════════════════
// BEAT SYSTEM (GP2) - The atomic unit of story
// ═══════════════════════════════════════════════════════════════════════════════

export type BeatType = 'action' | 'dialogue' | 'setting' | 'relation' | 'state'

export type ControlledVerb =
  // ACTION verbs (22)
  | 'MOVE' | 'TAKE' | 'GIVE' | 'USE' | 'ATTACK' | 'DEFEND' | 'CREATE' | 'DESTROY'
  | 'OBSERVE' | 'ENTER' | 'EXIT' | 'REVEAL' | 'CONCEAL' | 'PURSUE' | 'FLEE'
  | 'TOUCH' | 'BREAK' | 'BUILD' | 'SEARCH' | 'WAIT' | 'EXPRESS' | 'LOSE'
  // DIALOGUE verbs (10)
  | 'SAY' | 'ASK' | 'COMMAND' | 'WHISPER' | 'SHOUT' | 'PLEAD' | 'THREATEN'
  | 'CONFESS' | 'LIE' | 'NARRATE'
  // SETTING verbs (5)
  | 'DESCRIBE' | 'SHIFT' | 'REVEAL_SETTING' | 'WEATHER' | 'TIME'
  // RELATION verbs (10)
  | 'ALLY' | 'BETRAY' | 'LOVE' | 'FEAR' | 'TRUST' | 'DISTRUST' | 'SUBMIT'
  | 'DOMINATE' | 'FORGIVE' | 'ABANDON'
  // STATE verbs (9)
  | 'FEEL' | 'REALIZE' | 'DECIDE' | 'REMEMBER' | 'FORGET' | 'TRANSFORM'
  | 'DOUBT' | 'RESOLVE' | 'ENDURE'

export type SceneBoundaryReason = 
  | 'LOCATION_CHANGE' 
  | 'TIME_JUMP' 
  | 'CHARACTER_FOCUS' 
  | 'PARAGRAPH_COMPLETION'

export interface ProseSpan {
  start: number
  end: number
}

export interface BeatEntityRef {
  entityId: string
  name: string
  confidence: number
}

export interface BeatObject {
  entityId?: string
  entityName?: string
  text: string
  start?: number
  end?: number
  confidence: number
}

export interface Beat {
  id: string                    // Format: b_{scene_id}_{sequence}
  sceneId: string
  sequence: number
  type: BeatType
  proseSpan: ProseSpan
  item: BeatEntityRef
  verb: {
    canonical: ControlledVerb
    original: string
  }
  object?: BeatObject
  attempted?: boolean           // true = intent without execution
  sceneBoundaryReason?: SceneBoundaryReason
  rawProse: string              // Original prose chunk
  shorthandLine: string         // Compiled: → [chr:42]Marcus USE [prp:15]sword
  isConfirmed: boolean          // From Opus import vs auto-tagged
  confidence: number            // Tagger confidence 0-1
}

// ═══════════════════════════════════════════════════════════════════════════════
// TAGGED PROSE IR - Output from auto-tagger, input to compiler
// ═══════════════════════════════════════════════════════════════════════════════

export interface TaggedProseIR {
  beatId: string
  sceneId: string
  sequence: number
  type: BeatType
  proseSpan: ProseSpan
  item: BeatEntityRef
  verbHint: ControlledVerb
  verbOriginal: string
  object: BeatObject | null
  attempted?: boolean
  sceneBoundaryReason?: SceneBoundaryReason
  rawText: string
  confidence: number
}

// ═══════════════════════════════════════════════════════════════════════════════
// THREAD SYSTEM - Narrative arcs across the story
// ═══════════════════════════════════════════════════════════════════════════════

export type NarrativeType = 
  | 'main_plot' 
  | 'story_narrative' 
  | 'character_arc' 
  | 'subplot' 
  | 'thematic_arc'

export interface Thread {
  id: string
  name: string
  color: string
  narrativeType: NarrativeType
  description?: string
  isUserCreated: boolean
  isMainPlot?: boolean
  createdAt: string
  updatedAt: string
}

export interface SceneTag {
  sceneId: string
  threadId: string
  addedBy: 'USER' | 'AUTO' | 'IMPORT'
  addedAt: string
}

export interface ThreadCard {
  id: string
  threadId: string
  position: number
  title: string
  summary?: string
  isComplete: boolean          // false = outline only (red), true = has prose (green)
}

// ═══════════════════════════════════════════════════════════════════════════════
// SCENE SYSTEM (GP1) - Self-contained prose blocks
// ═══════════════════════════════════════════════════════════════════════════════

export type TimeOfDay = 'DAWN' | 'MORNING' | 'MIDDAY' | 'AFTERNOON' | 'DUSK' | 'NIGHT'

export interface Scene {
  id: string
  cp1Id: string                 // Parent episode/sequence
  title: string | null
  summary: string | null
  ordinal: number
  timeOfDay: TimeOfDay
  explicitTime?: string         // e.g., "3:42 AM"
  locationId?: string
  beats: Beat[]
  threadTags: SceneTag[]
  isComplete: boolean
  createdAt: string
  updatedAt: string
}

export interface SceneMoveOperation {
  sceneId: string
  sourceCp1Id: string
  targetCp1Id: string
  targetOrdinal: number
}

export interface LocationConflict {
  sceneId: string
  entityId: string
  entityName: string
  entityType: 'character' | 'prop'
  currentLocationId: string
  currentLocationName: string
  previousLocationId: string
  previousLocationName: string
  previousSceneId: string
  timeGapDetected: boolean      // If true, suppress warning
}

// ═══════════════════════════════════════════════════════════════════════════════
// CHARACTER PROFILE - 3-page structure
// ═══════════════════════════════════════════════════════════════════════════════

export type StateType = 'outfit' | 'mood' | 'injury' | 'transformation' | 'custom'

export interface CharacterState {
  id: string
  type: StateType
  description: string
  triggerBeatId: string         // State starts at this beat
  resolutionBeatId: string | null  // null = ongoing
  isActive: boolean             // Computed from current position
}

export interface ArcEvent {
  id: string
  beatId: string
  sceneId: string
  episodeId: string
  description: string
  type: 'development' | 'relationship' | 'conflict' | 'resolution'
  timestamp: string
}

export interface CharacterProfile {
  // Page 1: Identity & Appearance (sub-entry containers)
  identity: {
    name: string
    aliases: string[]
    role: string
    age?: string
    gender?: string
    race?: string
    factionAffiliation?: string
  }
  appearance: {
    summary: string
    body?: string
    headFace?: string
    hairLength?: string
    hairStyle?: string
    hairColor?: string
    skin?: string
    clothing?: string
    clothingStyle?: string
    posture?: string
  }
  personality: {
    coreTraits: string
    motivation: string
    behavior?: string
    psychology?: string
    fears?: string
    flaws?: string
  }
  vocal: {
    style: string
    speechPattern?: string
    vocalStyle?: string
    voiceDescription?: string
    elevenLabsVoiceId?: string
  }
  
  // Page 2: Arc (character-specific chronograph)
  arc: {
    startState?: string
    endState?: string
    events: ArcEvent[]
  }
  
  // Page 3: State (highlightable ranges)
  states: CharacterState[]
}

// ═══════════════════════════════════════════════════════════════════════════════
// ASK ACTOR SYSTEM - Morpheus chat and inline opinion
// ═══════════════════════════════════════════════════════════════════════════════

export type AskActorMode = 'sidebar' | 'inline' | null

export interface AskActorContext {
  characterId: string
  characterName: string
  // Timeline restriction - character only knows up to this point
  currentSceneId?: string
  currentEpisodeId?: string
  currentSequence?: number
}

export interface AskActorMessage {
  id: string
  role: 'system' | 'user' | 'assistant'
  content: string
  timestamp: string
  // For inline mode
  beatIds?: string[]
  highlightedProse?: string
}

export interface InlineOpinionRequest {
  characterId: string
  beatIds: string[]
  highlightedProse: string
  previousBeats: Beat[]         // Last 5 beats for context
}

export interface InlineOpinionResponse {
  reaction: string
  characterState: {
    outfit?: string
    mood?: string
    injuries?: string[]
  }
  suggestedDialogue?: string
}

// ═══════════════════════════════════════════════════════════════════════════════
// BOARD SYSTEM - Draft and Production boards
// ═══════════════════════════════════════════════════════════════════════════════

export type BoardType = 'draft' | 'production'

export interface BoardFrame {
  id: string
  beatId: string
  sceneId: string
  imageUrl: string | null
  prompt: string
  status: 'pending' | 'generating' | 'complete' | 'error'
  history: FrameIteration[]
  continuityChecked: boolean
  continuityIssues?: string[]
}

export interface FrameIteration {
  id: string
  imageUrl: string
  prompt: string
  createdAt: string
  isSelected: boolean
}

export interface BoardDialogue {
  id: string
  beatId: string
  speakerId: string
  speakerName: string
  content: string
  audioUrl?: string
  audioStatus: 'pending' | 'generating' | 'complete' | 'error'
  onScreen: boolean
  voiceOver: boolean
}

export interface ContinuityReport {
  sceneId: string
  frames: Array<{
    frameId: string
    issues: string[]
    characterAppearances: Record<string, {
      matchesPrevious: boolean
      differences: string[]
    }>
  }>
  generatedAt: string
}

// ═══════════════════════════════════════════════════════════════════════════════
// POINT HIERARCHY - Telescopic structure
// ═══════════════════════════════════════════════════════════════════════════════

export interface PointHierarchy {
  cp3: {
    id: string
    title: string
    summary: string
    children: CP2Point[]
  }
}

export interface CP2Point {
  id: string
  cp3Id: string
  title: string
  summary: string
  ordinal: number
  children: CP1Point[]
}

export interface CP1Point {
  id: string
  cp2Id: string
  title: string
  summary: string
  ordinal: number
  scenes: Scene[]
  hasDraftBoard: boolean
  hasProductionBoard: boolean
}

// ═══════════════════════════════════════════════════════════════════════════════
// CONTEXT CHAIN - For LLM operations
// ═══════════════════════════════════════════════════════════════════════════════

export interface ContextChain {
  cp3: {
    summary: string
    isStale: boolean
    staleSince?: string
  }
  cp2: {
    summary: string
    isStale: boolean
    staleSince?: string
  }
  cp1: {
    outline: string
    isStale: boolean
  }
  scene: {
    context: string
    location: string
    timeOfDay: TimeOfDay
  }
  targetBeat: Beat
  entities: {
    immediate: CharacterProfile[]      // Full detail
    scene: Array<{ id: string; name: string; summary: string }>
    mentioned: Array<{ id: string; name: string }>
  }
}

// ═══════════════════════════════════════════════════════════════════════════════
// STAGING AREA - For LLM-generated prose
// ═══════════════════════════════════════════════════════════════════════════════

export interface StagedProse {
  id: string
  content: string
  sourceBeatId?: string
  generatedAt: string
  status: 'staging' | 'editing' | 'accepted' | 'rejected'
  toneMatchBeats?: Beat[]         // Last 3-5 user-written beats for style anchor
}

// ═══════════════════════════════════════════════════════════════════════════════
// WORKSPACE STATE
// ═══════════════════════════════════════════════════════════════════════════════

export type WorkspaceView = 'world' | 'writer' | 'boards'
export type WriterSubView = 'script' | 'chronograph' | 'summary'
export type ScopeLevel = 'cp3' | 'cp2' | 'cp1' | 'scene' | 'beat'

export interface WorkspaceState {
  // Navigation
  activeView: WorkspaceView
  writerSubView: WriterSubView
  
  // Scope (drill-down state)
  scope: {
    level: ScopeLevel
    cp3Id?: string
    cp2Id?: string
    cp1Id?: string
    sceneId?: string
    beatId?: string
  }
  
  // Selection
  selection: {
    type: 'point' | 'entity' | 'beat' | 'scene'
    id: string
  } | null
  
  // Thread filter
  activeThreadId: string | null
  
  // Ask Actor
  askActor: {
    mode: AskActorMode
    characterId: string | null
    highlightedBeatIds: string[]
    isPinnedToMargin: boolean
  }
  
  // UI state
  isTaggerEnabled: boolean
  pendingReviewQueue: TaggedProseIR[]
  stagedProse: StagedProse | null
}

// ═══════════════════════════════════════════════════════════════════════════════
// API REQUEST/RESPONSE TYPES
// ═══════════════════════════════════════════════════════════════════════════════

export interface GenerateProseRequest {
  beatId: string
  contextChain: ContextChain
  styleAnchorBeats?: Beat[]
}

export interface MoveSceneRequest {
  sceneId: string
  targetCp1Id: string
  targetOrdinal: number
}

export interface SplitSceneRequest {
  sceneId: string
  splitAfterBeatId: string
  newSceneTitle?: string
}

export interface UpdateBeatRequest {
  beatId: string
  updates: Partial<{
    type: BeatType
    itemEntityId: string
    verb: ControlledVerb
    objectEntityId: string
    attempted: boolean
  }>
}

export interface CreateThreadRequest {
  name: string
  color: string
  narrativeType: NarrativeType
  description?: string
}

export interface TagSceneRequest {
  sceneId: string
  threadId: string
}
