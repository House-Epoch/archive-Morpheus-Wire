/**
 * Change Detector — Dirty Tracking & Selective Recomputation
 * ============================================================
 * Detects what changed since last computation and determines
 * which engines need to re-run.
 *
 * Change Categories:
 *   1. Entity changes (add/remove/rename) → Graph + Temporal + Narrative (full)
 *   2. Relationship changes (add/edit/remove) → Graph signals + Narrative roles/conflicts
 *   3. Script text changed (prosed out, expanded) → Temporal + Narrative (full)
 *   4. Structure changes (reorder scenes, summaries) → Temporal + Narrative
 *   5. Profile/world edits (personality, world_params) → Narrative LLM passes only
 *
 * Usage:
 *   const dirty = detectChanges(db, scriptText);
 *   const result = await reactToChanges(db, scriptText, dirty);
 */

import { createHash } from 'crypto';
import type Database from 'better-sqlite3';
import {
  getComputationState, setComputationState,
  getUnprocessedChanges, markChangesProcessed,
} from '../context/db.js';

// ─── Types ────────────────────────────────────────────────

export interface DirtySet {
  graph: boolean;
  temporal: boolean;
  narrative: boolean;
  narrativeLLM: boolean;
}

export interface ChangeDetail {
  category: number;
  type: string;
  description: string;
}

export interface DetectionResult {
  dirty: DirtySet;
  changes: ChangeDetail[];
  ledgerIds: number[];
}

export interface ReactResult {
  skipped: string[];
  ran: string[];
  durationMs: number;
  graphResult?: unknown;
  narrativeResult?: unknown;
}

// ─── Helpers ──────────────────────────────────────────────

function sha256(text: string): string {
  return createHash('sha256').update(text).digest('hex');
}

function tableExists(db: Database.Database, tableName: string): boolean {
  const row = db.prepare(
    "SELECT name FROM sqlite_master WHERE type='table' AND name=?"
  ).get(tableName) as { name: string } | undefined;
  return !!row;
}

function safeCount(db: Database.Database, table: string): number {
  if (!tableExists(db, table)) return 0;
  const row = db.prepare(`SELECT COUNT(*) as count FROM ${table}`).get() as { count: number };
  return row.count;
}

function structureHash(db: Database.Database): string {
  if (!tableExists(db, 'structure')) return '';
  const rows = db.prepare('SELECT id, title, idx, summary FROM structure ORDER BY idx').all() as Array<{
    id: string; title: string; idx: number; summary: string | null;
  }>;
  return sha256(JSON.stringify(rows));
}

// ─── Detection ────────────────────────────────────────────

/**
 * Detect what changed since last computation.
 * Compares current state against stored computation_state snapshots
 * and reads unprocessed change_ledger entries.
 */
export function detectChanges(
  db: Database.Database,
  scriptText: string
): DetectionResult {
  const changes: ChangeDetail[] = [];
  const dirty: DirtySet = { graph: false, temporal: false, narrative: false, narrativeLLM: false };

  // Ensure reactivity tables exist
  db.exec(`
    CREATE TABLE IF NOT EXISTS change_ledger (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      change_type TEXT NOT NULL, table_name TEXT, entity_name TEXT,
      field_name TEXT, old_value TEXT, new_value TEXT,
      impact_category INTEGER NOT NULL, processed INTEGER DEFAULT 0,
      created_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS computation_state (
      key TEXT PRIMARY KEY, value TEXT,
      updated_at TEXT DEFAULT (datetime('now'))
    );
  `);

  // ─── 1. Script hash comparison (Category 3) ─────────
  const currentScriptHash = sha256(scriptText);
  const storedScriptHash = getComputationState(db, 'script_hash');

  if (storedScriptHash === null) {
    changes.push({ category: 0, type: 'first_run', description: 'No previous computation state found — full run required' });
    dirty.graph = true;
    dirty.temporal = true;
    dirty.narrative = true;
    dirty.narrativeLLM = true;
    return { dirty, changes, ledgerIds: [] };
  }

  if (currentScriptHash !== storedScriptHash) {
    changes.push({ category: 3, type: 'script_changed', description: 'Script text hash mismatch — text was edited' });
    dirty.temporal = true;
    dirty.narrative = true;
    dirty.narrativeLLM = true;
  }

  // ─── 2. Entity count comparison (Category 1) ────────
  const currentEntityCount = safeCount(db, 'entity_registry');
  const storedEntityCount = parseInt(getComputationState(db, 'entity_count') ?? '0', 10);

  if (currentEntityCount !== storedEntityCount) {
    const diff = currentEntityCount - storedEntityCount;
    changes.push({
      category: 1, type: 'entity_count_changed',
      description: `Entity count: ${storedEntityCount} → ${currentEntityCount} (${diff > 0 ? '+' : ''}${diff})`,
    });
    dirty.graph = true;
    dirty.temporal = true;
    dirty.narrative = true;
    dirty.narrativeLLM = true;
  }

  // ─── 3. Relationship count comparison (Category 2) ──
  const currentRelCount = safeCount(db, 'character_relationships') + safeCount(db, 'faction_relationships');
  const storedRelCount = parseInt(getComputationState(db, 'relationship_count') ?? '0', 10);

  if (currentRelCount !== storedRelCount) {
    const diff = currentRelCount - storedRelCount;
    changes.push({
      category: 2, type: 'relationship_count_changed',
      description: `Relationship count: ${storedRelCount} → ${currentRelCount} (${diff > 0 ? '+' : ''}${diff})`,
    });
    dirty.graph = true;
    dirty.narrative = true;
  }

  // ─── 4. Structure hash comparison (Category 4) ──────
  const currentStructHash = structureHash(db);
  const storedStructHash = getComputationState(db, 'structure_hash');

  if (storedStructHash !== null && currentStructHash !== storedStructHash) {
    changes.push({ category: 4, type: 'structure_changed', description: 'Structure (outline) was modified' });
    dirty.temporal = true;
    dirty.narrative = true;
    dirty.narrativeLLM = true;
  }

  // ─── 5. Read unprocessed change_ledger entries ──────
  const ledgerEntries = getUnprocessedChanges(db);
  const ledgerIds = ledgerEntries.map(e => e.id);

  for (const entry of ledgerEntries) {
    const desc = [entry.change_type, entry.table_name, entry.entity_name, entry.field_name]
      .filter(Boolean).join(' / ');

    changes.push({
      category: entry.impact_category,
      type: entry.change_type,
      description: desc,
    });

    // Apply category impact
    switch (entry.impact_category) {
      case 1: // entity change
        dirty.graph = true;
        dirty.temporal = true;
        dirty.narrative = true;
        dirty.narrativeLLM = true;
        break;
      case 2: // relationship change
        dirty.graph = true;
        dirty.narrative = true;
        break;
      case 3: // script text change
        dirty.temporal = true;
        dirty.narrative = true;
        dirty.narrativeLLM = true;
        break;
      case 4: // structure change
        dirty.temporal = true;
        dirty.narrative = true;
        dirty.narrativeLLM = true;
        break;
      case 5: // profile/world edit
        dirty.narrativeLLM = true;
        break;
    }
  }

  return { dirty, changes, ledgerIds };
}

// ─── Selective Recomputation ──────────────────────────────

/**
 * Run only the engines that need updating based on the DirtySet.
 */
export async function reactToChanges(
  db: Database.Database,
  scriptText: string,
  detection: DetectionResult
): Promise<ReactResult> {
  const { dirty, ledgerIds } = detection;
  const startTime = Date.now();
  const skipped: string[] = [];
  const ran: string[] = [];
  let graphResult: unknown = undefined;
  let narrativeResult: unknown = undefined;

  // ─── Graph Engine ─────────────────────────────────────
  if (dirty.graph) {
    console.log('\n  [REACT] Running graph engine (canon mode)...');
    const { runGraphEngine } = await import('../graph/graph-engine.js');
    graphResult = await runGraphEngine(db, scriptText, 'canon');
    ran.push('graph(canon)');
  } else {
    skipped.push('graph');
  }

  // ─── Temporal (via graph engine re-run) ───────────────
  // Temporal is computed inside graph engine, so if graph ran, temporal ran too.
  // If only temporal is dirty (no graph change), we need to re-run graph engine
  // just for temporal + copresence.
  if (dirty.temporal && !dirty.graph) {
    console.log('\n  [REACT] Running graph engine (canon mode) for temporal recomputation...');
    const { runGraphEngine } = await import('../graph/graph-engine.js');
    graphResult = await runGraphEngine(db, scriptText, 'canon');
    ran.push('temporal(via graph)');
  } else if (!dirty.temporal) {
    skipped.push('temporal');
  }

  // ─── Narrative Engine ─────────────────────────────────
  if (dirty.narrative || dirty.narrativeLLM) {
    console.log('\n  [REACT] Running narrative engine...');
    const { runNarrativeEngine } = await import('../narrative/narrative-engine.js');

    if (dirty.narrative) {
      // Full narrative — all steps
      narrativeResult = await runNarrativeEngine(db, scriptText);
      ran.push('narrative(full)');
    } else if (dirty.narrativeLLM) {
      // LLM-only narrative — only re-run LLM passes (scene beats, story roles, arcs, profile)
      narrativeResult = await runNarrativeEngine(db, scriptText, { llmOnly: true });
      ran.push('narrative(llm-only)');
    }
  } else {
    skipped.push('narrative');
  }

  // ─── Mark ledger entries as processed ─────────────────
  if (ledgerIds.length > 0) {
    markChangesProcessed(db, ledgerIds);
  }

  // ─── Update computation state snapshot ────────────────
  snapshotComputationState(db, scriptText);

  const durationMs = Date.now() - startTime;
  return { skipped, ran, durationMs, graphResult, narrativeResult };
}

// ─── State Snapshot ───────────────────────────────────────

/**
 * Save the current state as the computation baseline.
 * Called after a full or partial recomputation.
 */
export function snapshotComputationState(
  db: Database.Database,
  scriptText: string
): void {
  setComputationState(db, 'script_hash', sha256(scriptText));
  setComputationState(db, 'entity_count', String(safeCount(db, 'entity_registry')));
  setComputationState(db, 'relationship_count',
    String(safeCount(db, 'character_relationships') + safeCount(db, 'faction_relationships'))
  );
  setComputationState(db, 'structure_hash', structureHash(db));
  setComputationState(db, 'graph_computed_at', new Date().toISOString());
  setComputationState(db, 'narrative_computed_at', new Date().toISOString());
}
