// ─── LucidLines Engine — Public API ─────────────────────────────
// Barrel export for all engine modules.
// The Electron main process imports from this package.

// Context & Database
export {
  initDatabase,
  migrateSchema,
  // Insert helpers
  insertProject,
  insertWorldParams,
  insertCharacter,
  insertCharacterRelationship,
  insertLocation,
  insertFaction,
  insertFactionRelationship,
  insertProp,
  insertNarrative,
  insertPlotPoint,
  insertStructure,
  insertEntityMention,
  insertCoOccurrence,
  updateImportanceScore,
  logExtraction,
  insertGraphSignal,
  insertTemporalPosition,
  insertSceneCopresence,
  insertDialogueStat,
  insertDialogueEdge,
  insertEntityProfile,
  insertEntityTemplateField,
  insertEmotionEdge,
  insertEntityAction,
  insertReferenceChain,
  insertEntityRegistration,
  insertChangeLedger,
  setComputationState,
  // Query helpers
  getProject,
  getWorldParams,
  getAllCharacters,
  getAllLocations,
  getAllFactions,
  getAllProps,
  getAllNarratives,
  getAllStructure,
  getExtractionLog,
  getCharacterRelationships,
  getAllCharacterRelationships,
  getAllFactionRelationships,
  getEntityMentions,
  getCoOccurrences,
  getGraphSignals,
  getTemporalPositions,
  getSceneCopresence,
  getDialogueStats,
  getDialogueEdges,
  getEntityRegistry,
  getRegisteredEntity,
  getEntityProfiles,
  getEntityProfileField,
  getEmotionEdges,
  getEntityActions,
  getReferenceChains,
  getUnprocessedChanges,
  markChangesProcessed,
  getComputationState,
  getBibleSummary,
} from './context/db.js';

// Discovery pipeline
export { runDiscoverPipeline } from './discover/discover-pipeline.js';
export type { EntityCandidate } from './discover/discover-pipeline.js';

// Resolution pipeline
export { runAudit, runResolve } from './resolve/resolve-pipeline.js';
export type { AuditResult, ResolveResult, ResolveOptions } from './resolve/resolve-pipeline.js';

// Graph engine
export { runGraphEngine } from './graph/graph-engine.js';
export type { GraphEngineResult } from './graph/graph-engine.js';

// Graph types
export type {
  GraphMode,
  GraphNode,
  GraphEdge,
  Graph,
  TemporalPosition,
  SceneCopresence,
  GraphSignals,
  DialogueStat,
  DialogueEdge,
} from './graph/types.js';

// Narrative engine
export { runNarrativeEngine } from './narrative/narrative-engine.js';
export type { NarrativeEngineResult } from './narrative/narrative-engine.js';

// Profile enrichment
export { runProfile } from './profile/profiler.js';
export type { PolishedEntityInput, ProfileOptions, ProfileResult } from './profile/profiler.js';

// World synthesis
export { runWorldSynthesis } from './profile/world-synthesis.js';
export type { WorldSynthesisResult } from './profile/world-synthesis.js';

// Entity templates
export { initEntityTemplates } from './profile/entity-templates.js';

// Table Index + Input Judge (CLR-002/002a/004A)
export { buildTableIndex } from './context/table-index.js';
export type { TableIndex, TableIndexEntry } from './context/table-index.js';
export { resolveContext, clearContextCache } from './context/input-judge.js';
export type {
  ContextStrategy, FieldRequestForm, JudgeResult, JudgeOptions,
} from './context/input-judge.js';

// Continuity (CLR-001/008)
export { checkContinuity } from './continuity/continuity-checker.js';
export type { ContinuityConflict, ContinuityResult } from './continuity/continuity-checker.js';
export { suggestFixes } from './continuity/fix-suggester.js';
export type { FixSuggestion, FixSuggestionResult } from './continuity/fix-suggester.js';

// Prompt generation (CLR-024/018)
export { generatePrompts, generateSingleBeatPrompt } from './prompts/prompt-generator.js';
export type { BeatPrompt, PromptGenerationResult, PromptOptions } from './prompts/prompt-generator.js';

// Reactivity / Change detection
export { detectChanges, reactToChanges, snapshotComputationState } from './react/change-detector.js';
export type { DirtySet, DetectionResult, ReactResult } from './react/change-detector.js';

// Type schemas (Zod)
export {
  WorldParamsSchema,
  CharacterSchema,
  LocationSchema,
  FactionSchema,
  PropSchema,
  NarrativeSchema,
  StructureNodeSchema,
} from './types/entities.js';
export type {
  WorldParams,
  Character,
  Location,
  Faction,
  Prop,
  Narrative,
  StructureNode,
} from './types/entities.js';

// Shared types
export type {
  ScriptFormat,
  ScriptSegment,
  ScriptChunk,
  ExtractionPhase,
  PhaseResult,
  WorldBible,
  TokenTier,
  ManifestEntry,
  BudgetPriority,
} from './types/index.js';

// Ingestion
export { estimateTokens, parseScript } from './ingestion/parser.js';

// API client (Claude CLI — replaces Grok)
export { chat, chatJSON, testConnection, setDefaultTier } from './api/claude-cli.js';
export type { LLMResponse, LLMOptions, ChatMessage, GrokResponse, GrokOptions } from './api/claude-cli.js';

// Model router
export { getModelId, getModelForTask, getModelIdForTask } from './api/model-router.js';
export type { ModelTier, TaskIntent } from './api/model-router.js';

// Point hierarchy (CLR-003/013/014)
export {
  SCOPE_TIERS, getGrainTier, getChildTier, getParentTier, isGrainTier,
} from './points/point-schema.js';
export { ProjectScope, PointTier, PointSchema } from './points/point-schema.js';
export type { Point } from './points/point-schema.js';
export {
  createPointTables,
  insertPoint, getChildPoints, getPoint, getPointsByTier,
  getSignaledPoints, updatePoint, deletePoint, reorderPoint,
  signalPoint, unsignalPoint, getSignalLog, getAncestorChain,
} from './points/point-crud.js';
export type { PointRow } from './points/point-crud.js';

// Save pipeline (CLR-001)
export {
  classifyDirtyFields, generateWarnings, commitSave, stageDirtyField,
} from './save/save-pipeline.js';
export type { SaveSource, DirtyField, SaveResult, SaveWarning } from './save/save-pipeline.js';
