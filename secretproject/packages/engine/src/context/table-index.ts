/**
 * Table Index — CLR-002
 * Builds a lightweight, names-only manifest of all project entities
 * organized into 5 categories. Used as Phase 1 input for the Input Judge.
 *
 * Categories:
 *   1. Characters (name, role, aliases)
 *   2. Locations (name, type)
 *   3. Factions (name, type)
 *   4. Props (name, type)
 *   5. Narratives (name, type, status)
 */
import type Database from 'better-sqlite3';
import {
  getAllCharacters, getAllLocations, getAllFactions, getAllProps,
  getAllNarratives, getGraphSignals,
} from './db.js';

// Row shapes for getAll* casts (db.ts returns untyped rows)
interface CharRow { id: string; name: string; role: string | null; species: string | null; aliases: string | null }
interface LocRow { id: string; name: string; type: string | null }
interface FacRow { id: string; name: string; type: string | null; leader: string | null }
interface PropR { id: string; name: string; type: string | null }
interface NarRow { id: string; name: string; type: string | null; status: string | null }
interface SignalRow { entity_name: string; importance_composite: number | null }

// ─── Types ────────────────────────────────────────────────────────

export interface TableIndexEntry {
  id: string;
  category: 'character' | 'location' | 'faction' | 'prop' | 'narrative';
  name: string;
  brief: string;           // one-line summary (role, type, status)
  relevanceScore: number;  // 0–1 composite from graph signals
}

export interface TableIndex {
  entries: TableIndexEntry[];
  /** Compact text block for LLM consumption (<2K tokens typically) */
  textBlock: string;
  /** Total number of entities */
  totalCount: number;
  builtAt: string;
}

// ─── Builder ──────────────────────────────────────────────────────

/**
 * Build the table index from DB state.
 * Scores each entity using graph signals (importance_composite) if available.
 */
export function buildTableIndex(db: Database.Database): TableIndex {
  const entries: TableIndexEntry[] = [];

  // Graph signal lookup (importance_composite as relevance)
  const signals = getGraphSignals(db) as SignalRow[];
  const signalMap = new Map<string, number>();
  for (const s of signals) {
    const existing = signalMap.get(s.entity_name) ?? 0;
    signalMap.set(s.entity_name, Math.max(existing, s.importance_composite ?? 0));
  }

  const maxImportance = Math.max(...signalMap.values(), 1);

  function score(name: string): number {
    const raw = signalMap.get(name) ?? 0;
    return maxImportance > 0 ? raw / maxImportance : 0;
  }

  // Characters
  for (const c of getAllCharacters(db) as CharRow[]) {
    entries.push({
      id: c.id,
      category: 'character',
      name: c.name,
      brief: [c.role, c.species, c.aliases].filter(Boolean).join(' | ') || 'character',
      relevanceScore: score(c.name),
    });
  }

  // Locations
  for (const l of getAllLocations(db) as LocRow[]) {
    entries.push({
      id: l.id,
      category: 'location',
      name: l.name,
      brief: l.type ?? 'location',
      relevanceScore: score(l.name),
    });
  }

  // Factions
  for (const f of getAllFactions(db) as FacRow[]) {
    entries.push({
      id: f.id,
      category: 'faction',
      name: f.name,
      brief: [f.type, f.leader].filter(Boolean).join(' — ') || 'faction',
      relevanceScore: score(f.name),
    });
  }

  // Props
  for (const p of getAllProps(db) as PropR[]) {
    entries.push({
      id: p.id,
      category: 'prop',
      name: p.name,
      brief: p.type ?? 'prop',
      relevanceScore: score(p.name),
    });
  }

  // Narratives
  for (const n of getAllNarratives(db) as NarRow[]) {
    entries.push({
      id: n.id,
      category: 'narrative',
      name: n.name,
      brief: [n.type, n.status].filter(Boolean).join(' — ') || 'narrative',
      relevanceScore: score(n.name),
    });
  }

  // Sort by relevance descending
  entries.sort((a, b) => b.relevanceScore - a.relevanceScore);

  return {
    entries,
    textBlock: formatTextBlock(entries),
    totalCount: entries.length,
    builtAt: new Date().toISOString(),
  };
}

// ─── Formatter ────────────────────────────────────────────────────

function formatTextBlock(entries: TableIndexEntry[]): string {
  const byCategory = new Map<string, TableIndexEntry[]>();
  for (const e of entries) {
    const arr = byCategory.get(e.category) ?? [];
    arr.push(e);
    byCategory.set(e.category, arr);
  }

  const sections: string[] = [];
  const order: TableIndexEntry['category'][] = ['character', 'location', 'faction', 'prop', 'narrative'];

  for (const cat of order) {
    const items = byCategory.get(cat);
    if (!items || items.length === 0) continue;
    const header = cat.charAt(0).toUpperCase() + cat.slice(1) + 's';
    const lines = items.map((e) => `  - ${e.name} (${e.brief})`);
    sections.push(`[${header}]\n${lines.join('\n')}`);
  }

  return sections.join('\n\n');
}
