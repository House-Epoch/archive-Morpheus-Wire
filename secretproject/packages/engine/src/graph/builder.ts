/**
 * Graph Builder — Construct a Graph from the SQLite database
 * ===========================================================
 * Reads entity data and relationship tables to build adjacency lists
 * that all graph algorithms operate on.
 *
 * Two build modes:
 *   buildGraphFromDb()     — Source mode: reads entity_mentions + entity_co_occurrences
 *   buildGraphFromCanon()  — Canon mode: reads entity_registry + entity_profiles
 *
 * Both produce the same Graph interface for algorithm consumption.
 */

import type Database from 'better-sqlite3';
import type { Graph, GraphNode, GraphEdge } from './types.js';

/** Check if a table exists in the database */
function tableExists(db: Database.Database, tableName: string): boolean {
  const row = db.prepare(
    "SELECT name FROM sqlite_master WHERE type='table' AND name=?"
  ).get(tableName) as { name: string } | undefined;
  return !!row;
}

/**
 * Build a Graph from source data (entity_mentions + entity_co_occurrences).
 * Used for Source Graph (bootstrap from raw ingested text).
 */
export function buildGraphFromDb(db: Database.Database): Graph {
  const nodes = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];
  const adjacency = new Map<string, Map<string, number>>();

  // 1. Load nodes from entity_mentions (if table exists)
  if (tableExists(db, 'entity_mentions')) {
    const mentions = db.prepare('SELECT * FROM entity_mentions').all() as Array<{
      entity_id: string;
      entity_type: string;
      entity_name: string;
      mention_count: number;
      grab_count: number;
    }>;

    for (const m of mentions) {
      nodes.set(m.entity_name, {
        id: m.entity_id,
        name: m.entity_name,
        type: m.entity_type as GraphNode['type'],
        mentionCount: m.mention_count,
        grabCount: m.grab_count,
      });
    }
  }

  // Fallback: if no entity_mentions, try entity_registry
  if (nodes.size === 0 && tableExists(db, 'entity_registry')) {
    const registry = db.prepare('SELECT * FROM entity_registry').all() as Array<{
      entity_name: string;
      entity_type: string;
      mention_count: number;
    }>;

    for (const r of registry) {
      nodes.set(r.entity_name, {
        id: r.entity_name,
        name: r.entity_name,
        type: r.entity_type as GraphNode['type'],
        mentionCount: r.mention_count ?? 0,
        grabCount: 0,
      });
    }
  }

  // 2. Load co-occurrence edges (if table exists)
  if (tableExists(db, 'entity_co_occurrences')) {
    const coOccs = db.prepare('SELECT * FROM entity_co_occurrences').all() as Array<{
      entity_a: string;
      entity_a_type: string;
      entity_b: string;
      entity_b_type: string;
      co_occurrence_count: number;
    }>;

    for (const c of coOccs) {
      edges.push({
        source: c.entity_a,
        target: c.entity_b,
        weight: c.co_occurrence_count,
        edgeType: 'co_occurrence',
      });
    }
  }

  // 3. Load relationship edges (character + faction)
  if (tableExists(db, 'character_relationships') && tableExists(db, 'characters')) {
    const charRels = db.prepare(`
      SELECT c.name as source_name, cr.target_name, cr.relationship_type
      FROM character_relationships cr
      JOIN characters c ON c.id = cr.character_id
    `).all() as Array<{ source_name: string; target_name: string; relationship_type: string }>;

    for (const r of charRels) {
      edges.push({
        source: r.source_name,
        target: r.target_name,
        weight: 1,
        edgeType: 'relationship',
        label: r.relationship_type,
      });
    }
  }

  if (tableExists(db, 'faction_relationships') && tableExists(db, 'factions')) {
    const facRels = db.prepare(`
      SELECT f.name as source_name, fr.target_name, fr.relationship_type
      FROM faction_relationships fr
      JOIN factions f ON f.id = fr.faction_id
    `).all() as Array<{ source_name: string; target_name: string; relationship_type: string }>;

    for (const r of facRels) {
      edges.push({
        source: r.source_name,
        target: r.target_name,
        weight: 1,
        edgeType: 'relationship',
        label: r.relationship_type,
      });
    }
  }

  // 4. Load dialogue edges (speaker ↔ addressee conversations)
  loadDialogueEdges(db, edges);

  // 5. Build adjacency lists (bidirectional for undirected analysis)
  buildAdjacency(edges, adjacency);

  return { nodes, edges, adjacency };
}

/**
 * Build a Graph from canon data (entity_registry + entity_profiles).
 * Used for Canon Graph (authored project body).
 * Same output format as buildGraphFromDb for algorithm compatibility.
 */
export function buildGraphFromCanon(db: Database.Database): Graph {
  const nodes = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];
  const adjacency = new Map<string, Map<string, number>>();

  // 1. Load nodes from entity_registry
  if (tableExists(db, 'entity_registry')) {
    const registry = db.prepare('SELECT * FROM entity_registry').all() as Array<{
      entity_name: string;
      entity_type: string;
      mention_count: number;
    }>;

    for (const r of registry) {
      nodes.set(r.entity_name, {
        id: r.entity_name,
        name: r.entity_name,
        type: r.entity_type as GraphNode['type'],
        mentionCount: r.mention_count ?? 0,
        grabCount: 0,
      });
    }
  }

  // 2. Load co-occurrence edges
  if (tableExists(db, 'entity_co_occurrences')) {
    const coOccs = db.prepare('SELECT * FROM entity_co_occurrences').all() as Array<{
      entity_a: string;
      entity_b: string;
      co_occurrence_count: number;
    }>;

    for (const c of coOccs) {
      edges.push({
        source: c.entity_a,
        target: c.entity_b,
        weight: c.co_occurrence_count,
        edgeType: 'co_occurrence',
      });
    }
  }

  // 3. Relationship edges (same as source — these are authored data)
  if (tableExists(db, 'character_relationships') && tableExists(db, 'characters')) {
    const charRels = db.prepare(`
      SELECT c.name as source_name, cr.target_name, cr.relationship_type
      FROM character_relationships cr
      JOIN characters c ON c.id = cr.character_id
    `).all() as Array<{ source_name: string; target_name: string; relationship_type: string }>;

    for (const r of charRels) {
      edges.push({
        source: r.source_name,
        target: r.target_name,
        weight: 1,
        edgeType: 'relationship',
        label: r.relationship_type,
      });
    }
  }

  if (tableExists(db, 'faction_relationships') && tableExists(db, 'factions')) {
    const facRels = db.prepare(`
      SELECT f.name as source_name, fr.target_name, fr.relationship_type
      FROM faction_relationships fr
      JOIN factions f ON f.id = fr.faction_id
    `).all() as Array<{ source_name: string; target_name: string; relationship_type: string }>;

    for (const r of facRels) {
      edges.push({
        source: r.source_name,
        target: r.target_name,
        weight: 1,
        edgeType: 'relationship',
        label: r.relationship_type,
      });
    }
  }

  // 4. Load dialogue edges (speaker ↔ addressee conversations)
  loadDialogueEdges(db, edges);

  // 5. Build adjacency lists
  buildAdjacency(edges, adjacency);

  return { nodes, edges, adjacency };
}

/** Load dialogue_edges table as graph edges (if table exists) */
function loadDialogueEdges(db: Database.Database, edges: GraphEdge[]): void {
  if (!tableExists(db, 'dialogue_edges')) return;
  const dEdges = db.prepare('SELECT speaker, addressee, exchange_count FROM dialogue_edges').all() as Array<{
    speaker: string; addressee: string; exchange_count: number;
  }>;
  for (const d of dEdges) {
    edges.push({
      source: d.speaker,
      target: d.addressee,
      weight: d.exchange_count,
      edgeType: 'dialogue',
    });
  }
}

/** Shared adjacency builder — bidirectional for undirected analysis */
function buildAdjacency(
  edges: GraphEdge[],
  adjacency: Map<string, Map<string, number>>
): void {
  for (const edge of edges) {
    // Forward
    if (!adjacency.has(edge.source)) adjacency.set(edge.source, new Map());
    const fwd = adjacency.get(edge.source)!;
    fwd.set(edge.target, (fwd.get(edge.target) ?? 0) + edge.weight);

    // Reverse
    if (!adjacency.has(edge.target)) adjacency.set(edge.target, new Map());
    const rev = adjacency.get(edge.target)!;
    rev.set(edge.source, (rev.get(edge.source) ?? 0) + edge.weight);
  }
}
