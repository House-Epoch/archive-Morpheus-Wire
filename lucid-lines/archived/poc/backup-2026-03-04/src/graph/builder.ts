/**
 * Graph Builder — Construct a Graph from the SQLite database
 * ===========================================================
 * Reads entity_mentions, entity_co_occurrences, and relationship tables
 * to build adjacency lists that all graph algorithms operate on.
 */

import type Database from 'better-sqlite3';
import type { Graph, GraphNode, GraphEdge } from './types.js';

/**
 * Build a Graph object from the existing database tables.
 * This is the foundation all graph algorithms read from.
 */
export function buildGraphFromDb(db: Database.Database): Graph {
  const nodes = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];
  const adjacency = new Map<string, Map<string, number>>();

  // 1. Load nodes from entity_mentions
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

  // 2. Load co-occurrence edges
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

  // 3. Load relationship edges (character + faction)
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

  // 4. Build adjacency lists (bidirectional for undirected analysis)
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

  return { nodes, edges, adjacency };
}
