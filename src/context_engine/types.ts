/**
 * Context Engine — Shared Types
 *
 * Single canonical definition for all shared interfaces.
 * All modules import from here.
 */

// ─── Script Format ────────────────────────────────────────────────────────────

export type ScriptFormat = 'screenplay' | 'markdown_script' | 'prose' | 'document' | 'lore';

// ─── Scene Parser Types ───────────────────────────────────────────────────────

export type Emotion = 'hostile' | 'tense' | 'fearful' | 'warm' | 'playful' | 'reverent' | 'neutral';

export interface DialogueLine {
  character: string;
  text: string;
  emotion?: Emotion;
  parenthetical?: string;
  offset: number;
}

export interface SceneFrame {
  scene_number: number;
  location: string;
  time_of_day: string;
  int_ext: string;
  characters_present: string[];
  action_description: string;
  mood_keywords: string[];
  dialogue_lines: DialogueLine[];
  scene_heading: string;
  raw_text: string;
  offset: number;
}

// ─── Entity Extractor Types ───────────────────────────────────────────────────

export interface EntityFields {
  name: string;
  entityType: string;
  hairLength: string | null;
  hairStyle: string | null;
  hairColor: string | null;
  build: string | null;
  skin: string | null;
  clothing: string[];
  clothingStyle: string | null;
  props: string[];
  locationType: string | null;
  era: string | null;
  ageDescriptor: string | null;
  materialContext: string[];
  vocalStyle: string | null;
  spatialContext: string | null;
  dynamics: string | null;
  narrativeDevice: string | null;
  rawDescription: string;
}

// ─── Resolve Pipeline Types ───────────────────────────────────────────────────

export interface EntityCandidate {
  name: string;
  mentionCount: number;
  contexts: string[];
  entityType: string;
}

export interface ScoredEntity {
  name: string;
  mentionCount: number;
  deducedType: string;
  confidence: number;
  scores: Record<string, unknown>;
  reasoning: string;
}

export interface AliasGroup {
  canonical: string;
  aliases: string[];
  confidence: number;
  signals: string[];
}

export interface ResolveResult {
  confirmed: ScoredEntity[];
  noise: ScoredEntity[];
  aliases: AliasGroup[];
  stats: Record<string, number>;
}

export interface DialogueInfo {
  speakerLines: Record<string, number>;
  addressees: Set<string>;
}

// ─── Dialogue Parser Types ────────────────────────────────────────────────────

export interface DialogueEdge {
  speaker: string;
  addressee: string;
  exchangeCount: number;
  sample: string;
}

// ─── Graph Builder Types ──────────────────────────────────────────────────────

export interface GraphNode {
  name: string;
  entityType: 'character' | 'location';
  sceneCount: number;
  dialogueCount: number;
  importance: number;
  metadata?: {
    age?: string;
    gender?: string;
    summary?: string;
  };
}

export interface GraphEdge {
  source: string;
  target: string;
  weight: number;
  edgeType: 'co-occurrence' | 'dialogue' | 'transition' | 'possession' | 'containment' | 'authority' | 'conflict' | 'kinship' | 'alliance' | 'aversion';
  evidence?: string[];
  aversion_hypothesis?: 'alias' | 'separation' | 'unknown';
}

export interface EntityGraph {
  nodes: Record<string, GraphNode>;
  edges: GraphEdge[];
  sceneTransitions: Array<[number, number]>;
  edgesByType: Record<string, GraphEdge[]>;
}

// ─── Composition Engine Types ─────────────────────────────────────────────────

export interface CompositionResult {
  shot: string;
  angle: string;
  placement: string;
  grouping: string;
  focus: string;
  movement: string;
  blocking: string;
  transition: string;
  lens: string;
  rule: string;
}

// ─── Entity Enricher Types ────────────────────────────────────────────────────

export interface Mention {
  text: string;
  sceneNumber: number;
  offset: number;
}

export interface EntityProfile {
  name: string;
  entityType: 'character' | 'location' | 'prop' | 'faction';
  mentions: Mention[];
  relations: Record<string, number>;
  sceneIds: number[];
  actorHint: string;
  ageVariants: string[];
  lowConfidence: boolean;
}

export interface EnrichedEntity {
  name: string;
  entityType: string;
  rawEvidence: string[];
  structuredFields: Record<string, string>;
  glyphChain: string[];
  glyphPromptFragment: string;
  lowConfidence: boolean;
}

export interface WorldContext {
  era: string;
  culture: string;
  clothing_norms: string;
  architecture_style: string;
  color_palette: string;
  lighting_style: string;
  mood: string;
  technology_level?: string;
  technology_items?: string;
  infrastructure?: string;
  biome?: string;
  climate?: string;
  flora_desc?: string;
  natural_mood?: string;
}

// ─── Glyph Schema Types ───────────────────────────────────────────────────────

export type NodeType = 'entity' | 'field' | 'relation' | 'domain' | 'category' | 'value';

export interface GlyphNode {
  glyphId: string;
  label: string;
  content: string;
  nodeType: NodeType;
  metadata: Record<string, string>;
}

export interface GlyphEdge {
  sourceGlyph: string;
  targetGlyph: string;
  relation: string;
}

// ─── Point Engine Types ───────────────────────────────────────────────────────

export type GlyphTable = Record<string, string>;

export interface PointRecord {
  id: number;
  source_id: number;
  parent_id: number | null;
  point_class: 'coarse' | 'grain';
  point_type: string;
  // coarse_level: 3=CP3, 2=CP2, 1=CP1
  coarse_level?: number;
  // grain_level: 1=GP1 (scene), 2=GP2 (beat), 3=GP3 (frame)
  grain_level?: number;
  title: string;
  summary?: string;
  prose?: string;
  ordinal: number;
  location_id?: string | null;
  breadcrumb?: string;
}

export interface FrameComponent {
  id?: number;
  point_id: number;
  // GP3 component types: dialogue, action, signals (unified visual+narration)
  component_type: 'action' | 'dialogue' | 'signals';
  content: string;
  speaker?: string | null;
  ordinal: number;
}

export interface PointCharacter {
  point_id: number;
  entity_id: string | null;
  character_name: string;
}

export interface PointDB {
  storePoint(opts: {
    sourceId: number;
    parentId: number | null;
    pointClass: 'coarse' | 'grain';
    pointType: string;
    coarseLevel?: number;
    grainLevel?: number;
    title: string;
    summary?: string;
    prose?: string;
    ordinal: number;
  }): number;

  getPoint(id: number): PointRecord | null;
  getPointChildren(id: number): PointRecord[];
  getPointsBySource(sourceId: number, opts?: { pointClass?: string; pointType?: string }): PointRecord[];
  updateBreadcrumb(id: number): void;
  updateSummary(id: number, summary: string): void;
  updateLocationId(id: number, locationId: string): void;
  storeFrameComponent(pointId: number, componentType: string, content: string, opts?: { speaker?: string; ordinal?: number }): void;
  getFrameComponents(pointId: number): FrameComponent[];
  storePointGlyph(pointId: number, glyph: string, domain: string, source: string): void;
  getPointGlyphChain(pointId: number, inherit?: boolean): string[];
  getPointGlyphsWithDomain(pointId: number): Array<{ glyph_id: string; glyph_domain: string }>;
  getPointCharacters(pointId: number): PointCharacter[];
  linkPointCharacter(pointId: number, entityId: string | null, characterName: string): void;
  getGlyphs(entityId: string): string[];
  getEntities(sourceId: number): Array<{ entity_id: string; entity_name: string }>;
}

export interface NarrativeEvent {
  type: 'point' | 'scene' | 'frame';
  title?: string;
  description?: string;
  characters_present?: string[];
  location?: string;
  mood?: string;
  time?: string;
}

export interface IngestResult {
  counts: Record<string, number>;
  ids: Record<string, number[]>;
}

// ─── Behavior Signal Types ─────────────────────────────────────────────────────

export interface BehaviorHints {
  dialogueCount: number;
  actionSubject: number;    // 'Name verbed' — character as agent
  passiveContext: number;   // 'the Name was/grew/stood' — location/object signal
  possessiveLinks: number;  // 'Name's thing' — ownership
  headerPresence: number;   // appears in INT./EXT. slug lines — location signal
  possessedObjects: string[]; // objects after 'Name's ___' — prop candidates
}

export interface BehaviorEdge {
  source: string;
  target: string;
  edgeType: 'possession' | 'contains' | 'action' | 'dialogue' | 'co-occurrence';
  weight: number;
  evidence: string[];
}

// ─── Temporal and Narrative Analysis Types ─────────────────────────────────

export interface TemporalPhase {
  sceneRange: [number, number];  // start/end scene indices
  edgeType: string;              // co-occurrence, dialogue, conflict, etc.
  intensity: number;             // edge weight in this phase
}

export interface TemporalArc {
  entityA: string;
  entityB: string;
  phases: TemporalPhase[];
  trajectory: 'stable' | 'growing' | 'declining' | 'volatile' | 'one-shot';
  peakScene: number;
}

export interface NarrativeRole {
  role: 'protagonist' | 'antagonist' | 'mentor' | 'ally' | 'catalyst' | 'background';
  confidence: number;
  signals: string[];
}

export interface GraphMetrics {
  totalNodes: number;
  totalEdges: number;
  density: number;            // edges / max_possible_edges
  avgDegree: number;
  avgClusteringCoeff: number; // local clustering coefficient averaged
  diameter: number;           // longest shortest path
  components: number;         // connected components count
  isolatedNodes: string[];    // entities with zero edges
  bridgeEdges: Array<{ source: string; target: string }>; // edges whose removal disconnects
}
