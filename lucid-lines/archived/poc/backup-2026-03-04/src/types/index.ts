/**
 * Shared types for LucidLines POC.
 */

/** Script formats the parser can handle. */
export type ScriptFormat = 'md' | 'txt' | 'pdf';

/** A parsed segment of a script. */
export interface ScriptSegment {
  index: number;
  type: 'scene' | 'chapter' | 'section' | 'block';
  title?: string;
  content: string;
  charCount: number;
  estimatedTokens: number;
}

/** A chunk ready for API consumption. */
export interface ScriptChunk {
  index: number;
  segments: ScriptSegment[];
  totalChars: number;
  estimatedTokens: number;
}

/** Extraction phase identifiers. */
export type ExtractionPhase =
  | 'world-params'
  | 'locations'
  | 'factions'
  | 'characters'
  | 'props'
  | 'narratives'
  | 'structure';

/** Result from a single extraction phase. */
export interface PhaseResult<T> {
  phase: ExtractionPhase;
  entities: T[];
  usage: {
    promptTokens: number;
    completionTokens: number;
    totalTokens: number;
  };
  durationMs: number;
}

/** Complete World Bible output. */
export interface WorldBible {
  projectName: string;
  sourceFile: string;
  extractedAt: string;
  worldParams: import('./entities.js').WorldParams;
  locations: import('./entities.js').Location[];
  factions: import('./entities.js').Faction[];
  characters: import('./entities.js').Character[];
  props: import('./entities.js').Prop[];
  narratives: import('./entities.js').Narrative[];
  structure: import('./entities.js').StructureNode[];
  totalUsage: {
    promptTokens: number;
    completionTokens: number;
    totalTokens: number;
    totalCost: number;
  };
}

/** Token tier for manifest entries. */
export type TokenTier = 'full' | 'summary' | 'minimal';

/** Manifest entry for an entity. */
export interface ManifestEntry {
  entityId: string;
  entityType: string;
  name: string;
  tokenEstimates: Record<TokenTier, number>;
}

/** Budget priority levels. */
export type BudgetPriority = 'p1' | 'p2' | 'p3' | 'p4';
