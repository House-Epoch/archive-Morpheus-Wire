/**
 * Story Graph — Core Types
 * ========================
 * Shared interfaces for graph nodes, edges, and the graph structure.
 * All graph algorithms operate on these types.
 *
 * Graph Engine is MODAL:
 *   mode='source' → runs on raw ingested text + resolved entities (bootstrap, run-once)
 *   mode='canon'  → runs on authored project body (living graph, dirty tracking)
 * Same algorithms, different data source. See graph-engine.ts.
 */

export type GraphMode = 'source' | 'canon';

export interface GraphNode {
  id: string;
  name: string;
  type: 'character' | 'location' | 'faction' | 'prop';
  mentionCount: number;
  grabCount: number;
}

export interface GraphEdge {
  source: string;   // entity name (not ID — names are the universal key)
  target: string;
  weight: number;
  edgeType: 'co_occurrence' | 'relationship' | 'dialogue';
  label?: string;   // relationship type label (ally, enemy, etc.)
}

export interface Graph {
  nodes: Map<string, GraphNode>;
  edges: GraphEdge[];
  /** Adjacency list: nodeName → Map<neighborName, totalWeight> */
  adjacency: Map<string, Map<string, number>>;
}

export interface TemporalPosition {
  entityId: string;
  entityName: string;
  entityType: string;
  firstOffset: number;
  lastOffset: number;
  peakOffset: number;
  /** Fraction of the script the entity spans (0-1) */
  presenceRatio: number;
  firstSegment: string;
  peakSegment: string;
  lastSegment: string;
}

export interface SceneCopresence {
  structureId: string;
  structureTitle: string;
  entityId: string;
  entityName: string;
  entityType: string;
  mentionCount: number;
}

export interface GraphSignals {
  entityId: string;
  pagerank: number;
  betweenness: number;
  degreeCentrality: number;
  communityId: string;
  importanceComposite: number;
}

export interface DialogueStat {
  entityName: string;
  lineCount: number;
  wordCount: number;
  uniqueAddressees: number;
  addresseeList: string;
}

export interface DialogueEdge {
  speaker: string;
  addressee: string;
  exchangeCount: number;
  sampleContext: string;
}
