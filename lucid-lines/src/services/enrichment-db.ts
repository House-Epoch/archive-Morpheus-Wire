/**
 * Enrichment DB — SQLite mirror for entity enrichment data with breadcrumb chains
 * and glyph inheritance. Port of glyph_enrichment_db.py.
 */

import Database from 'better-sqlite3';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
import type { PipelineLogger } from '../lib/pipeline-logger.js';

const SCHEMA = `
CREATE TABLE IF NOT EXISTS sources (
  source_id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_name TEXT UNIQUE NOT NULL,
  source_path TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS world_context (
  source_id INTEGER REFERENCES sources(source_id),
  field_name TEXT NOT NULL,
  field_text TEXT NOT NULL,
  PRIMARY KEY (source_id, field_name)
);

CREATE TABLE IF NOT EXISTS entities (
  entity_id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER REFERENCES sources(source_id),
  entity_name TEXT NOT NULL,
  entity_type TEXT NOT NULL,
  low_confidence INTEGER DEFAULT 0,
  actor_hint TEXT DEFAULT '',
  scene_ids TEXT DEFAULT '',
  UNIQUE(source_id, entity_name)
);

CREATE TABLE IF NOT EXISTS entity_fields (
  entity_id INTEGER REFERENCES entities(entity_id),
  field_name TEXT NOT NULL,
  field_text TEXT NOT NULL,
  PRIMARY KEY (entity_id, field_name)
);

CREATE TABLE IF NOT EXISTS entity_evidence (
  evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_id INTEGER REFERENCES entities(entity_id),
  mention_text TEXT NOT NULL,
  scene_number INTEGER,
  offset INTEGER
);

CREATE TABLE IF NOT EXISTS entity_glyphs (
  entity_id INTEGER REFERENCES entities(entity_id),
  glyph_id TEXT NOT NULL,
  source_field TEXT NOT NULL,
  PRIMARY KEY (entity_id, glyph_id)
);

CREATE TABLE IF NOT EXISTS entity_factions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_id INTEGER REFERENCES entities(entity_id),
  faction_entity_id INTEGER REFERENCES entities(entity_id),
  rank TEXT DEFAULT '',
  UNIQUE(entity_id, faction_entity_id)
);

CREATE TABLE IF NOT EXISTS points (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER REFERENCES sources(source_id),
  parent_id INTEGER REFERENCES points(id),
  point_class TEXT NOT NULL,
  point_type TEXT NOT NULL,
  tier_level INTEGER,
  grain_level INTEGER,
  title TEXT,
  summary TEXT,
  prose TEXT,
  ordinal INTEGER DEFAULT 0,
  breadcrumb TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS point_characters (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  point_id INTEGER REFERENCES points(id),
  entity_id INTEGER REFERENCES entities(entity_id),
  character_name TEXT NOT NULL,
  role TEXT
);

CREATE TABLE IF NOT EXISTS point_glyphs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  point_id INTEGER REFERENCES points(id),
  glyph_id TEXT NOT NULL,
  glyph_domain TEXT,
  source_field TEXT
);

CREATE TABLE IF NOT EXISTS frame_components (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  frame_point_id INTEGER REFERENCES points(id),
  component_type TEXT NOT NULL,
  content TEXT NOT NULL,
  speaker TEXT,
  ordinal INTEGER DEFAULT 0
);
`;

// ─── Row types ────────────────────────────────────────────────────────────────

export interface SourceRow {
  source_id: number;
  source_name: string;
  source_path: string | null;
}

export interface EntityRow {
  entity_id: number;
  source_id: number;
  entity_name: string;
  entity_type: string;
  low_confidence: number;
  actor_hint: string;
  scene_ids: string;
}

export interface PointRow {
  id: number;
  source_id: number;
  parent_id: number | null;
  point_class: string;
  point_type: string;
  tier_level: number | null;
  grain_level: number | null;
  title: string | null;
  summary: string | null;
  prose: string | null;
  ordinal: number;
  breadcrumb: string | null;
}

// ─── EnrichmentDB ─────────────────────────────────────────────────────────────

export class EnrichmentDB {
  private db: Database.Database;
  private logger?: PipelineLogger;

  constructor(dbPath: string, logger?: PipelineLogger) {
    this.logger = logger;
    mkdirSync(dirname(dbPath), { recursive: true });
    this.db = new Database(dbPath);
    this.db.pragma('journal_mode = WAL');
    try {
      this.db.exec(SCHEMA);
      this.logger?.debug('enrichment-db', 'Schema initialised', { dbPath });
    } catch (err) {
      this.logger?.error('enrichment-db', 'Schema init failed', err instanceof Error ? err : undefined, { dbPath });
      throw err;
    }
  }

  close(): void {
    this.db.close();
  }

  // ─── Source management ────────────────────────────────────────────────────

  upsertSource(name: string, path = ''): number {
    try {
      this.db
        .prepare('INSERT OR IGNORE INTO sources (source_name, source_path) VALUES (?, ?)')
        .run(name, path);
      const row = this.db
        .prepare('SELECT source_id FROM sources WHERE source_name = ?')
        .get(name) as { source_id: number };
      this.logger?.debug('enrichment-db', 'upsertSource', { name, sourceId: row.source_id });
      return row.source_id;
    } catch (err) {
      this.logger?.error('enrichment-db', 'upsertSource failed', err instanceof Error ? err : undefined, { name });
      throw err;
    }
  }

  getSourceId(name: string): number {
    const row = this.db
      .prepare('SELECT source_id FROM sources WHERE source_name = ?')
      .get(name) as { source_id: number } | undefined;
    if (!row) throw new Error(`Source not found: ${name}`);
    return row.source_id;
  }

  // ─── Entity management ────────────────────────────────────────────────────

  upsertEntity(
    sourceId: number,
    name: string,
    entityType: string,
    opts: { lowConfidence?: boolean; actorHint?: string; sceneIds?: string | number[] } = {},
  ): number {
    try {
      const sceneIds = Array.isArray(opts.sceneIds)
        ? opts.sceneIds.join(',')
        : (opts.sceneIds ?? '');
      this.db
        .prepare(
          'INSERT OR IGNORE INTO entities (source_id, entity_name, entity_type, low_confidence, actor_hint, scene_ids) VALUES (?, ?, ?, ?, ?, ?)',
        )
        .run(sourceId, name, entityType, opts.lowConfidence ? 1 : 0, opts.actorHint ?? '', sceneIds);
      const row = this.db
        .prepare('SELECT entity_id FROM entities WHERE source_id = ? AND entity_name = ?')
        .get(sourceId, name) as { entity_id: number } | undefined;
      if (!row) throw new Error(`Entity not found after upsert: ${name}`);
      this.logger?.debug('enrichment-db', 'upsertEntity', { name, entityType, entityId: row.entity_id });
      return row.entity_id;
    } catch (err) {
      this.logger?.error('enrichment-db', 'upsertEntity failed', err instanceof Error ? err : undefined, { name, entityType });
      throw err;
    }
  }

  getEntityId(sourceId: number, name: string): number {
    const row = this.db
      .prepare('SELECT entity_id FROM entities WHERE source_id = ? AND entity_name = ?')
      .get(sourceId, name) as { entity_id: number } | undefined;
    if (!row) throw new Error(`Entity not found: ${name}`);
    return row.entity_id;
  }

  // ─── Field storage ────────────────────────────────────────────────────────

  setEntityField(entityId: number, fieldName: string, fieldText: string): void {
    this.db
      .prepare(
        'INSERT OR REPLACE INTO entity_fields (entity_id, field_name, field_text) VALUES (?, ?, ?)',
      )
      .run(entityId, fieldName, fieldText);
  }

  getEntityField(entityId: number, fieldName: string): string {
    const row = this.db
      .prepare('SELECT field_text FROM entity_fields WHERE entity_id = ? AND field_name = ?')
      .get(entityId, fieldName) as { field_text: string } | undefined;
    return row?.field_text ?? '';
  }

  getEntityFields(entityId: number): Record<string, string> {
    const rows = this.db
      .prepare('SELECT field_name, field_text FROM entity_fields WHERE entity_id = ?')
      .all(entityId) as { field_name: string; field_text: string }[];
    return Object.fromEntries(rows.map((r) => [r.field_name, r.field_text]));
  }

  // ─── Entity glyph storage ─────────────────────────────────────────────────

  addEntityGlyph(entityId: number, glyphId: string, sourceField: string): void {
    this.db
      .prepare(
        'INSERT OR REPLACE INTO entity_glyphs (entity_id, glyph_id, source_field) VALUES (?, ?, ?)',
      )
      .run(entityId, glyphId, sourceField);
  }

  setEntityGlyphs(entityId: number, glyphs: Array<[string, string]>): void {
    this.db.prepare('DELETE FROM entity_glyphs WHERE entity_id = ?').run(entityId);
    const stmt = this.db.prepare(
      'INSERT OR REPLACE INTO entity_glyphs (entity_id, glyph_id, source_field) VALUES (?, ?, ?)',
    );
    for (const [glyphId, sourceField] of glyphs) {
      stmt.run(entityId, glyphId, sourceField);
    }
  }

  getGlyphs(entityId: number): string[] {
    const rows = this.db
      .prepare('SELECT glyph_id FROM entity_glyphs WHERE entity_id = ?')
      .all(entityId) as { glyph_id: string }[];
    return rows.map((r) => r.glyph_id);
  }

  getGlyphChain(entityId: number): string {
    return this.getGlyphs(entityId).join(' ∧ ');
  }

  // ─── Point graph ──────────────────────────────────────────────────────────

  upsertPoint(opts: {
    sourceId: number;
    parentId?: number | null;
    pointClass: string;
    pointType: string;
    tierLevel?: number | null;
    grainLevel?: number | null;
    title?: string | null;
    summary?: string | null;
    prose?: string | null;
    ordinal?: number;
  }): number {
    try {
      const result = this.db
        .prepare(
          'INSERT INTO points (source_id, parent_id, point_class, point_type, tier_level, grain_level, title, summary, prose, ordinal) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        )
        .run(
          opts.sourceId,
          opts.parentId ?? null,
          opts.pointClass,
          opts.pointType,
          opts.tierLevel ?? null,
          opts.grainLevel ?? null,
          opts.title ?? null,
          opts.summary ?? null,
          opts.prose ?? null,
          opts.ordinal ?? 0,
        );
      const pointId = result.lastInsertRowid as number;
      this.logger?.debug('enrichment-db', 'upsertPoint', { pointClass: opts.pointClass, pointType: opts.pointType, pointId });
      return pointId;
    } catch (err) {
      this.logger?.error('enrichment-db', 'upsertPoint failed', err instanceof Error ? err : undefined, { pointClass: opts.pointClass, pointType: opts.pointType });
      throw err;
    }
  }

  updateBreadcrumb(pointId: number): void {
    const ancestors = this.getPointAncestors(pointId);
    const self = this.db
      .prepare('SELECT title, point_type FROM points WHERE id = ?')
      .get(pointId) as { title: string | null; point_type: string } | undefined;

    const titles = ancestors.map((a) => a.title ?? `[${a.point_type}]`);
    if (self) titles.push(self.title ?? `[point ${pointId}]`);

    this.db
      .prepare('UPDATE points SET breadcrumb = ? WHERE id = ?')
      .run(titles.join(' > '), pointId);
  }

  rebuildBreadcrumbs(sourceId: number): void {
    const rows = this.db
      .prepare('SELECT id FROM points WHERE source_id = ? ORDER BY id')
      .all(sourceId) as { id: number }[];
    this.logger?.debug('enrichment-db', 'rebuildBreadcrumbs start', { sourceId, count: rows.length });
    for (const r of rows) {
      this.updateBreadcrumb(r.id);
    }
    this.logger?.debug('enrichment-db', 'rebuildBreadcrumbs done', { sourceId, count: rows.length });
  }

  getPointAncestors(pointId: number): PointRow[] {
    const chain: PointRow[] = [];
    let current = pointId;
    while (true) {
      const row = this.db
        .prepare('SELECT * FROM points WHERE id = ?')
        .get(current) as PointRow | undefined;
      if (!row || row.parent_id == null) break;
      current = row.parent_id;
      const parent = this.db
        .prepare('SELECT * FROM points WHERE id = ?')
        .get(current) as PointRow;
      chain.push(parent);
    }
    chain.reverse();
    return chain;
  }

  getPointGlyphChain(pointId: number, inherit = false): string[] {
    const pointIds: number[] = [];
    if (inherit) {
      const ancestors = this.getPointAncestors(pointId);
      pointIds.push(...ancestors.map((a) => a.id));
    }
    pointIds.push(pointId);

    const seen = new Set<string>();
    const result: string[] = [];
    for (const pid of pointIds) {
      const rows = this.db
        .prepare('SELECT glyph_id FROM point_glyphs WHERE point_id = ? ORDER BY id')
        .all(pid) as { glyph_id: string }[];
      for (const r of rows) {
        if (!seen.has(r.glyph_id)) {
          result.push(r.glyph_id);
          seen.add(r.glyph_id);
        }
      }
    }
    return result;
  }

  getPointGlyphsWithDomain(pointId: number): Array<{ glyph_id: string; glyph_domain: string }> {
    return (this.db
      .prepare('SELECT glyph_id, glyph_domain FROM point_glyphs WHERE point_id = ? AND glyph_domain IS NOT NULL ORDER BY id')
      .all(pointId) as Array<{ glyph_id: string; glyph_domain: string | null }>)
      .filter((r): r is { glyph_id: string; glyph_domain: string } => r.glyph_domain != null);
  }

  addPointGlyph(pointId: number, glyphId: string, glyphDomain?: string, sourceField?: string): void {
    this.db
      .prepare(
        'INSERT INTO point_glyphs (point_id, glyph_id, glyph_domain, source_field) VALUES (?, ?, ?, ?)',
      )
      .run(pointId, glyphId, glyphDomain ?? null, sourceField ?? null);
  }

  addPointCharacter(
    pointId: number,
    entityId: number,
    characterName: string,
    role?: string,
  ): void {
    this.db
      .prepare(
        'INSERT INTO point_characters (point_id, entity_id, character_name, role) VALUES (?, ?, ?, ?)',
      )
      .run(pointId, entityId, characterName, role ?? null);
  }

  // ─── World context ────────────────────────────────────────────────────────

  setWorldContext(sourceId: number, fieldName: string, fieldText: string): void {
    this.db
      .prepare(
        'INSERT OR REPLACE INTO world_context (source_id, field_name, field_text) VALUES (?, ?, ?)',
      )
      .run(sourceId, fieldName, fieldText);
  }

  getWorldContext(sourceId: number): Record<string, string> {
    const rows = this.db
      .prepare('SELECT field_name, field_text FROM world_context WHERE source_id = ?')
      .all(sourceId) as { field_name: string; field_text: string }[];
    return Object.fromEntries(rows.map((r) => [r.field_name, r.field_text]));
  }

  getWorldXml(sourceId: number): string {
    const ctx = this.getWorldContext(sourceId);
    const lines = ['<world_context>'];
    for (const [key, value] of Object.entries(ctx)) {
      if (value && value !== 'unknown') {
        lines.push(`  <${key}>${value}</${key}>`);
      }
    }
    lines.push('</world_context>');
    return lines.join('\n');
  }

  // ─── Export helpers ───────────────────────────────────────────────────────

  exportPoints(sourceId: number): PointRow[] {
    return this.db
      .prepare('SELECT * FROM points WHERE source_id = ? ORDER BY ordinal, id')
      .all(sourceId) as PointRow[];
  }
}
