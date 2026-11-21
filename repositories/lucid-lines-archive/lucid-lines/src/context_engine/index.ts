/**
 * Context Engine — Public API
 *
 * Re-exports all public types and classes from the context engine package.
 */

// ── Types ──────────────────────────────────────────────────────────────────────
export type {
  ScriptFormat,
  Emotion,
  DialogueLine,
  DialogueEdge,
  SceneFrame,
  EntityFields,
  EntityCandidate,
  ScoredEntity,
  AliasGroup,
  ResolveResult,
  DialogueInfo,
  GraphNode,
  GraphEdge,
  EntityGraph,
  CompositionResult,
  Mention,
  EntityProfile,
  EnrichedEntity,
  WorldContext,
  NodeType,
  GlyphNode,
  GlyphEdge,
  GlyphTable,
  PointRecord,
  FrameComponent,
  PointCharacter,
  PointDB,
  NarrativeEvent,
  IngestResult,
  BehaviorHints,
  BehaviorEdge,
} from './types.js';

// ── Extraction ─────────────────────────────────────────────────────────────────
export { parseScript, detectFormat, parseScriptAuto } from './extraction/scene-parser.js';
export { normalizeSourceText, lintScript, applyAutoFixes } from './extraction/script-linter.js';
export type { LintSuggestion, LintReport, VocabularyProfile, VariantGroup } from './extraction/script-linter.js';
export { findSceneMarkers, checkSceneMarkers } from './extraction/scene-normalizer.js';
export type { SceneMarker } from './extraction/scene-normalizer.js';
export {
  extractAllEntities,
  extractCharacterFields,
  extractLocationFields,
} from './extraction/entity-extractor.js';
export {
  runResolve,
  scoreEntityTypes,
  detectAliases,
  filterNoise,
  buildDialogueInfo,
  scoreBehavior,
} from './extraction/resolve-pipeline.js';
export {
  gateEntitiesDeterministic,
  verifyEntitiesDeterministic,
  isMorphologicalRelative,
  isEthnonymPair,
} from './extraction/deterministic-entity-gate.js';
export type {
  EntityGateSeed,
  EntityGateDecision,
  EntityGateResult,
  GatableEntityType,
} from './extraction/deterministic-entity-gate.js';
export { buildBehaviorEdges } from './extraction/behavior-graph.js';
export { parseDialogue, buildDialogueEdges } from './extraction/dialogue-parser.js';

// ── Enrichment ─────────────────────────────────────────────────────────────────
export { EntityEnricher } from './enrichment/entity-enricher.js';
export { buildGraph, getTopCharacters, getCharacterConnections, getSceneCharacters } from './enrichment/graph-builder.js';

// ── Structure ──────────────────────────────────────────────────────────────────
export {
  CompositionEngine,
  createCompositionResult,
  compositionAsDict,
  getGlyphChainFromResult,
} from './structure/composition-engine.js';
export { PointEngine, COARSE_TYPES, GRAIN_TYPES } from './structure/point-engine.js';

// ── Glyphs ─────────────────────────────────────────────────────────────────────
export { GlyphGraph } from './glyphs/schema.js';
export { LIBRARY, MEDIA_PRESET, buildLibraryGraph } from './glyphs/library.js';
export {
  buildSymbolicPrompt,
  buildNodeQuery,
  buildTracePrompt,
  buildScopePrompt,
} from './glyphs/prompter.js';
export type { FramePromptResult } from './glyphs/auto-prompter.js';
export {
  buildFramePrompt,
  getLighting,
  getShotType,
  findKeyword,
  findAllKeywords,
  ENV_GLYPH,
  INT_EXT_GLYPH,
  TIME_GLYPH,
  HAIR_LENGTH_GLYPH,
  HAIR_STYLE_GLYPH,
  HAIR_COLOR_GLYPH,
  BUILD_GLYPH,
  SKIN_GLYPH,
  CLOTHING_GLYPH,
  CLOTHING_STYLE_GLYPH,
  CLOTHING_LOWER_GLYPH,
  CLOTHING_FEET_GLYPH,
  CLOTHING_ACCESSORY_GLYPH,
  CLOTHING_FIT_GLYPH,
  CLOTHING_FABRIC_GLYPH,
  CLOTHING_INNER_GLYPH,
  CLOTHING_OUTFIT_GLYPH,
  CLOTHING_STYLE_EXTENDED,
  PROP_GLYPH,
  ERA_GLYPH,
  MOOD_GLYPH,
  ACTION_KEYWORDS,
  POSTURE_GLYPH,
  MATERIAL_MAP,
  VOCAL_TONE_MAP,
  VOCAL_PACE_MAP,
  COLOR_GLYPH,
  SCENE_EVENT_KEYWORDS,
  DYNAMICS_KEYWORDS,
  DY_EMOTION_KEYWORDS,
  SCENE_INTENSITY_MAP,
  SPATIAL_POSITION_MAP,
  SPATIAL_FOCAL_MAP,
  NARRATIVE_BEAT_MAP,
  NARRATIVE_SCOPE_MAP,
  LIGHTING_KEYWORD_MAP,
  resolveCharacterFactionGlyphs,
} from './glyphs/auto-prompter.js';

// ── Engine ─────────────────────────────────────────────────────────────────────
export { ContextEngine } from './engine.js';
export type { ContextEngineOptions, ContextEngineResult, ScenePromptResult } from './engine.js';
