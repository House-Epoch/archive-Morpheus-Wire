/**
 * Graph Engine — Modal Orchestrator
 * ===================================
 * Single engine, two modes:
 *   mode='source' → runs on raw ingested text + resolved entities (bootstrap, run-once)
 *   mode='canon'  → runs on authored project body (living graph, dirty tracking)
 *
 * Same algorithms (PageRank, centrality, communities, temporal, scene co-presence,
 * dialogue, importance). Different data source and storage context.
 *
 * Usage:
 *   const result = await runGraphEngine(db, scriptText, 'source');
 *   const result = await runGraphEngine(db, scriptText, 'canon');
 */

import type Database from 'better-sqlite3';
import type { GraphMode, Graph } from './types.js';
import { buildGraphFromDb, buildGraphFromCanon } from './builder.js';
import { rankedPageRank } from './pagerank.js';
import { computeBetweenness, computeDegreeCentrality } from './centrality.js';
import { detectCommunities, getCommunityList } from './community.js';
import { computeTemporalPositions, buildSegmentBoundaries } from './temporal.js';
import { computeSceneCopresence, getSceneSummaries } from './scene-presence.js';
import { computeImportance } from './importance.js';
import {
  insertGraphSignal, insertTemporalPosition, insertSceneCopresence,
  insertDialogueStat, insertDialogueEdge,
} from '../context/db.js';

export interface GraphEngineResult {
  mode: GraphMode;
  graph: Graph;
  nodeCount: number;
  edgeCount: number;
  signals: number;
  temporalCount: number;
  copresenceCount: number;
  dialogueLines: number;
  dialogueEdges: number;
}

/**
 * Run the full graph analysis pipeline in the specified mode.
 *
 * mode='source': Reads from entity_mentions + entity_co_occurrences (raw ingestion data).
 *                Bootstraps the project. Run once, disposable.
 *
 * mode='canon':  Reads from the same tables but populated with authored/reviewed data.
 *                Living graph. Dirty tracking applies here.
 *
 * Both modes run identical algorithms and store results with graph_mode tag.
 */
export async function runGraphEngine(
  db: Database.Database,
  scriptText: string,
  mode: GraphMode
): Promise<GraphEngineResult> {
  // Ensure graph tables exist
  db.exec(`
    CREATE TABLE IF NOT EXISTS graph_signals (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_id TEXT NOT NULL, entity_name TEXT NOT NULL,
      pagerank REAL DEFAULT 0, betweenness REAL DEFAULT 0, degree_centrality REAL DEFAULT 0,
      community_id TEXT, importance_composite REAL DEFAULT 0,
      graph_mode TEXT NOT NULL DEFAULT 'source'
    );
    CREATE TABLE IF NOT EXISTS temporal_positions (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_id TEXT, entity_name TEXT, entity_type TEXT,
      first_offset INTEGER, last_offset INTEGER, peak_offset INTEGER,
      presence_ratio REAL DEFAULT 0,
      first_segment TEXT, peak_segment TEXT, last_segment TEXT
    );
    CREATE TABLE IF NOT EXISTS scene_copresence (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      structure_id TEXT, structure_title TEXT,
      entity_id TEXT, entity_name TEXT, entity_type TEXT,
      mention_count INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS dialogue_stats (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT, line_count INTEGER DEFAULT 0, word_count INTEGER DEFAULT 0,
      unique_addressees INTEGER DEFAULT 0, addressee_list TEXT
    );
    CREATE TABLE IF NOT EXISTS dialogue_edges (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      speaker TEXT, addressee TEXT, exchange_count INTEGER DEFAULT 1, sample_context TEXT
    );
  `);

  // Clear previous data for this mode only
  db.prepare('DELETE FROM graph_signals WHERE graph_mode = ?').run(mode);
  // Temporal/copresence/dialogue — clear all (shared across modes for now)
  if (mode === 'source') {
    db.exec('DELETE FROM temporal_positions');
    db.exec('DELETE FROM scene_copresence');
    db.exec('DELETE FROM dialogue_stats');
    db.exec('DELETE FROM dialogue_edges');
  }

  const scriptLength = scriptText.length;

  console.log(`\nGRAPH ENGINE — mode: ${mode.toUpperCase()}`);
  console.log(`${'='.repeat(60)}\n`);

  // ─── 1. Build graph from DB data ────────────────────────
  const graph = mode === 'canon' ? buildGraphFromCanon(db) : buildGraphFromDb(db);
  console.log(`Graph loaded: ${graph.nodes.size} nodes, ${graph.edges.length} edges\n`);

  if (graph.nodes.size === 0) {
    console.log('No graph data found. Ensure entities are extracted first.\n');
    return {
      mode, graph, nodeCount: 0, edgeCount: 0,
      signals: 0, temporalCount: 0, copresenceCount: 0,
      dialogueLines: 0, dialogueEdges: 0,
    };
  }

  // ─── 2. PageRank ─────────────────────────────────────────
  const prRanked = rankedPageRank(graph);
  console.log(`STRUCTURAL IMPORTANCE (PageRank)`);
  for (let i = 0; i < Math.min(15, prRanked.length); i++) {
    const r = prRanked[i];
    const bar = '\u2588'.repeat(Math.round(r.score * 200));
    console.log(`  ${String(i + 1).padStart(2)}. ${r.name.padEnd(25)} ${r.score.toFixed(4)}  ${bar}`);
  }
  console.log();

  // ─── 3. Betweenness Centrality ───────────────────────────
  const betweenness = computeBetweenness(graph);
  const betRanked = Array.from(betweenness.entries())
    .map(([name, score]) => ({ name, score }))
    .sort((a, b) => b.score - a.score);

  console.log(`BRIDGE CHARACTERS (Betweenness Centrality)`);
  for (let i = 0; i < Math.min(10, betRanked.length); i++) {
    const r = betRanked[i];
    if (r.score < 0.001) break;
    console.log(`  ${String(i + 1).padStart(2)}. ${r.name.padEnd(25)} ${r.score.toFixed(4)}`);
  }
  console.log();

  // ─── 4. Degree Centrality ────────────────────────────────
  const degreeCentrality = computeDegreeCentrality(graph);

  // ─── 5. Community Detection ──────────────────────────────
  const communityLabels = detectCommunities(graph);
  const communities = getCommunityList(communityLabels);

  console.log(`COMMUNITIES (auto-detected: ${communities.length} clusters)`);
  for (let i = 0; i < communities.length; i++) {
    const c = communities[i];
    if (c.size < 2) continue;
    const label = String.fromCharCode(65 + i);
    console.log(`  Cluster ${label} (${c.size}): ${c.members.join(', ')}`);
  }
  console.log();

  // ─── 6. Temporal Positioning ─────────────────────────────
  // Load structures (handle missing table)
  let structures: Array<{ id: string; title: string; idx: number }> = [];
  try {
    structures = db.prepare('SELECT id, title, idx FROM structure ORDER BY idx').all() as typeof structures;
  } catch { /* table may not exist */ }
  const segBoundaries = buildSegmentBoundaries(scriptText, structures);

  // Build entity list from available source
  let entityList: Array<{ id: string; name: string; type: string }> = [];
  try {
    entityList = (db.prepare('SELECT entity_id, entity_name, entity_type FROM entity_mentions').all() as Array<{
      entity_id: string; entity_name: string; entity_type: string;
    }>).map((e) => ({ id: e.entity_id, name: e.entity_name, type: e.entity_type }));
  } catch { /* table may not exist */ }

  // Fallback to entity_registry if entity_mentions is empty/missing
  if (entityList.length === 0) {
    try {
      entityList = (db.prepare('SELECT entity_name, entity_type FROM entity_registry').all() as Array<{
        entity_name: string; entity_type: string;
      }>).map((e) => ({ id: e.entity_name, name: e.entity_name, type: e.entity_type }));
    } catch { /* table may not exist */ }
  }

  const temporal = computeTemporalPositions(scriptText, entityList, segBoundaries);

  if (mode === 'source') {
    for (const t of temporal) {
      insertTemporalPosition(db, t.entityId, t.entityName, t.entityType,
        t.firstOffset, t.lastOffset, t.peakOffset, t.presenceRatio,
        t.firstSegment, t.peakSegment, t.lastSegment);
    }
  }

  console.log(`TIMELINE`);
  const timelineChars = temporal
    .filter((t) => t.entityType === 'character' && t.firstOffset >= 0)
    .sort((a, b) => a.firstOffset - b.firstOffset);

  const barWidth = 50;
  console.log(`  ${''.padEnd(22)} 0%${''.padEnd(barWidth / 2 - 5)}50%${''.padEnd(barWidth / 2 - 5)}100%`);
  for (const t of timelineChars) {
    const startPct = t.firstOffset / scriptLength;
    const endPct = t.lastOffset / scriptLength;
    const peakPct = t.peakOffset / scriptLength;

    const startCol = Math.round(startPct * barWidth);
    const endCol = Math.round(endPct * barWidth);
    const peakCol = Math.round(peakPct * barWidth);

    let bar = '';
    for (let i = 0; i < barWidth; i++) {
      if (i === peakCol) bar += '\u2593';
      else if (i >= startCol && i <= endCol) bar += '\u2591';
      else bar += ' ';
    }

    console.log(`  ${t.entityName.padEnd(22)} ${bar}  span=${(t.presenceRatio * 100).toFixed(0)}%`);
  }
  console.log();

  // ─── 7. Scene Co-presence ────────────────────────────────
  const copresence = computeSceneCopresence(scriptText, entityList, segBoundaries);
  const sceneSummaries = getSceneSummaries(copresence);

  if (mode === 'source') {
    for (const cp of copresence) {
      insertSceneCopresence(db, cp.structureId, cp.structureTitle,
        cp.entityId, cp.entityName, cp.entityType, cp.mentionCount);
    }
  }

  console.log(`SCENE CO-PRESENCE`);
  for (const scene of sceneSummaries) {
    const charEntities = scene.entities
      .filter((e) => e.type === 'character')
      .slice(0, 6);
    if (charEntities.length === 0) continue;
    console.log(`  ${scene.scene}: ${charEntities.map((e) => `${e.name}(${e.mentions})`).join(', ')}`);
  }
  console.log();

  // ─── 8. Dialogue Analysis ────────────────────────────────
  const { parseDialogue, buildDialogueEdges: buildDEdges, buildDialogueStats } = await import('../discover/dialogue-parser.js');

  let knownChars: string[] = [];
  try {
    knownChars = (db.prepare('SELECT name FROM characters').all() as Array<{ name: string }>)
      .map((c) => c.name);
  } catch { /* table may not exist */ }

  // Fallback to entity_registry for character names
  if (knownChars.length === 0) {
    try {
      knownChars = (db.prepare("SELECT entity_name FROM entity_registry WHERE entity_type = 'character'").all() as Array<{ entity_name: string }>)
        .map((c) => c.entity_name);
    } catch { /* table may not exist */ }
  }
  const dialogueLines = parseDialogue(scriptText, knownChars);
  const dEdges = buildDEdges(dialogueLines);
  const dialogueStats = buildDialogueStats(dialogueLines, dEdges);

  if (mode === 'source') {
    for (const stat of dialogueStats) {
      insertDialogueStat(db, stat.entityName, stat.lineCount, stat.wordCount,
        stat.uniqueAddressees, stat.addresseeList);
    }
    for (const edge of dEdges) {
      insertDialogueEdge(db, edge.speaker, edge.addressee, edge.exchangeCount, edge.sampleContext);
    }
  }

  console.log(`DIALOGUE ANALYSIS (${dialogueLines.length} lines parsed)`);
  if (dialogueStats.length > 0) {
    console.log(`  Speaking Characters:`);
    for (const s of dialogueStats.slice(0, 10)) {
      console.log(`    ${s.entityName.padEnd(22)} ${s.lineCount} lines, ${s.wordCount} words, talks to ${s.uniqueAddressees} others`);
    }
    console.log();
    if (dEdges.length > 0) {
      console.log(`  Dialogue Pairs:`);
      for (const e of dEdges.slice(0, 10)) {
        console.log(`    ${e.speaker} \u2194 ${e.addressee}: ${e.exchangeCount} exchanges`);
      }
    }
  } else {
    console.log(`  No dialogue patterns detected`);
  }
  console.log();

  // ─── 9. 5-Factor Importance ──────────────────────────────
  const prScores = new Map(prRanked.map((r) => [r.name, r.score]));
  let charRoles = new Map<string, string>();
  try {
    charRoles = new Map(
      (db.prepare('SELECT name, role FROM characters').all() as Array<{ name: string; role: string }>)
        .map((c) => [c.name, c.role] as [string, string])
    );
  } catch { /* table may not exist */ }

  const importanceInputs = entityList.map((e) => ({
    entityId: e.id,
    entityName: e.name,
    entityType: e.type,
    entityRole: charRoles.get(e.name) ?? undefined,
    pagerank: prScores.get(e.name) ?? 0,
    degreeCentrality: degreeCentrality.get(e.name) ?? 0,
    temporalPresence: temporal.find((t) => t.entityId === e.id)?.presenceRatio ?? 0,
  }));

  const importanceResults = computeImportance(importanceInputs);
  importanceResults.sort((a, b) => b.composite - a.composite);

  // Store graph signals with mode tag
  for (const imp of importanceResults) {
    const communityId = communityLabels.get(imp.entityName) ?? 'none';
    insertGraphSignal(db, imp.entityId, imp.entityName,
      prScores.get(imp.entityName) ?? 0,
      betweenness.get(imp.entityName) ?? 0,
      degreeCentrality.get(imp.entityName) ?? 0,
      communityId, imp.composite, mode);
  }

  console.log(`COMPOSITE IMPORTANCE (5-factor)`);
  console.log(`  ${'Entity'.padEnd(22)} ${'Score'.padEnd(7)} ${'PR'.padEnd(6)} ${'Conn'.padEnd(6)} ${'Time'.padEnd(6)} ${'Type'.padEnd(6)} ${'Sem'.padEnd(5)}`);
  console.log(`  ${'─'.repeat(60)}`);
  for (const r of importanceResults.slice(0, 15)) {
    console.log(`  ${r.entityName.padEnd(22)} ${r.composite.toFixed(3).padEnd(7)} ${r.factors.pagerank.toFixed(2).padEnd(6)} ${r.factors.connections.toFixed(2).padEnd(6)} ${r.factors.temporal.toFixed(2).padEnd(6)} ${r.factors.typeWeight.toFixed(2).padEnd(6)} ${r.factors.semantic.toFixed(2)}`);
  }

  console.log(`\n${'='.repeat(60)}`);
  console.log(`Graph engine (${mode}) complete. Data stored in DB.`);
  console.log(`  Graph signals: ${importanceResults.length} (mode: ${mode})`);
  console.log(`  Temporal positions: ${temporal.filter((t) => t.firstOffset >= 0).length}`);
  console.log(`  Scene co-presence: ${copresence.length}`);
  console.log(`  Dialogue lines: ${dialogueLines.length}`);
  console.log(`  Dialogue edges: ${dEdges.length}`);
  console.log(`${'='.repeat(60)}`);

  return {
    mode,
    graph,
    nodeCount: graph.nodes.size,
    edgeCount: graph.edges.length,
    signals: importanceResults.length,
    temporalCount: temporal.filter((t) => t.firstOffset >= 0).length,
    copresenceCount: copresence.length,
    dialogueLines: dialogueLines.length,
    dialogueEdges: dEdges.length,
  };
}
