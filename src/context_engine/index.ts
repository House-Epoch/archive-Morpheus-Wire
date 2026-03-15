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
} from './types.js';

// ── Extraction ─────────────────────────────────────────────────────────────────
export { parseScript, detectFormat, parseScriptAuto } from './extraction/scene-parser.js';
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
} from './extraction/resolve-pipeline.js';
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
  PROP_GLYPH,
  ERA_GLYPH,
  MOOD_GLYPH,
  ACTION_KEYWORDS,
} from './glyphs/auto-prompter.js';

// ── Engine ─────────────────────────────────────────────────────────────────────
export { ContextEngine } from './engine.js';
export type { ContextEngineOptions, ContextEngineResult, ScenePromptResult } from './engine.js';
