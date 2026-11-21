/**
 * Point CRUD — insert, query, update, delete, reorder points.
 */
import type Database from 'better-sqlite3';
import { randomUUID } from 'crypto';
import type { PointTier } from './point-schema.js';

export interface PointRow {
  id: string;
  project_id: string;
  parent_id: string | null;
  tier: string;
  point_type: string | null;
  idx: number;
  title: string;
  content_dialogue: string | null;
  content_visual: string | null;
  content_action: string | null;
  content_state: string | null;
  narrative_thread_id: string | null;
  tension_score: number | null;
  signaled: number; // SQLite boolean: 0 or 1
  created_at: string;
  updated_at: string;
}

/** Ensure point tables exist (called during migration) */
export function createPointTables(db: Database.Database): void {
  db.exec(`
    CREATE TABLE IF NOT EXISTS points (
      id TEXT PRIMARY KEY,
      project_id TEXT NOT NULL,
      parent_id TEXT,
      tier TEXT NOT NULL,
      point_type TEXT,
      idx INTEGER NOT NULL DEFAULT 0,
      title TEXT NOT NULL DEFAULT '',
      content_dialogue TEXT,
      content_visual TEXT,
      content_action TEXT,
      content_state TEXT,
      narrative_thread_id TEXT,
      tension_score REAL,
      signaled INTEGER NOT NULL DEFAULT 0,
      created_at TEXT DEFAULT (datetime('now')),
      updated_at TEXT DEFAULT (datetime('now')),
      FOREIGN KEY (parent_id) REFERENCES points(id) ON DELETE CASCADE
    );

    CREATE INDEX IF NOT EXISTS idx_points_parent ON points(parent_id);
    CREATE INDEX IF NOT EXISTS idx_points_tier ON points(tier);
    CREATE INDEX IF NOT EXISTS idx_points_project ON points(project_id);

    CREATE TABLE IF NOT EXISTS signal_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      point_id TEXT NOT NULL,
      action TEXT NOT NULL,
      reason TEXT,
      created_at TEXT DEFAULT (datetime('now')),
      FOREIGN KEY (point_id) REFERENCES points(id) ON DELETE CASCADE
    );
  `);
}

/** Insert a new point. Returns the new row. */
export function insertPoint(
  db: Database.Database,
  projectId: string,
  parentId: string | null,
  tier: PointTier,
  title: string,
  opts: {
    pointType?: string;
    contentDialogue?: string;
    contentVisual?: string;
    contentAction?: string;
    contentState?: string;
    narrativeThreadId?: string;
  } = {}
): PointRow {
  const id = randomUUID();

  // Get next idx for this parent
  const maxIdx = db.prepare(
    `SELECT COALESCE(MAX(idx), -1) as max_idx FROM points WHERE parent_id IS ? AND project_id = ?`
  ).get(parentId, projectId) as { max_idx: number };
  const idx = maxIdx.max_idx + 1;

  db.prepare(`
    INSERT INTO points (id, project_id, parent_id, tier, point_type, idx, title,
      content_dialogue, content_visual, content_action, content_state, narrative_thread_id)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
  `).run(
    id, projectId, parentId, tier, opts.pointType ?? null, idx, title,
    opts.contentDialogue ?? null, opts.contentVisual ?? null,
    opts.contentAction ?? null, opts.contentState ?? null,
    opts.narrativeThreadId ?? null
  );

  return db.prepare('SELECT * FROM points WHERE id = ?').get(id) as PointRow;
}

/** Get all children of a parent point (or root points if parentId is null). */
export function getChildPoints(db: Database.Database, projectId: string, parentId: string | null): PointRow[] {
  return db.prepare(
    `SELECT * FROM points WHERE project_id = ? AND parent_id IS ? ORDER BY idx`
  ).all(projectId, parentId) as PointRow[];
}

/** Get a single point by id. */
export function getPoint(db: Database.Database, pointId: string): PointRow | undefined {
  return db.prepare('SELECT * FROM points WHERE id = ?').get(pointId) as PointRow | undefined;
}

/** Get all points for a project, optionally filtered by tier. */
export function getPointsByTier(db: Database.Database, projectId: string, tier?: PointTier): PointRow[] {
  if (tier) {
    return db.prepare('SELECT * FROM points WHERE project_id = ? AND tier = ? ORDER BY idx').all(projectId, tier) as PointRow[];
  }
  return db.prepare('SELECT * FROM points WHERE project_id = ? ORDER BY tier, idx').all(projectId) as PointRow[];
}

/** Get all signaled points for a project. */
export function getSignaledPoints(db: Database.Database, projectId: string): PointRow[] {
  return db.prepare(
    'SELECT * FROM points WHERE project_id = ? AND signaled = 1 ORDER BY idx'
  ).all(projectId) as PointRow[];
}

/** Update point fields. */
export function updatePoint(
  db: Database.Database,
  pointId: string,
  fields: Partial<{
    title: string;
    content_dialogue: string | null;
    content_visual: string | null;
    content_action: string | null;
    content_state: string | null;
    narrative_thread_id: string | null;
    tension_score: number | null;
    point_type: string | null;
  }>
): PointRow | undefined {
  const entries = Object.entries(fields).filter(([, v]) => v !== undefined);
  if (entries.length === 0) return getPoint(db, pointId);

  const setClauses = entries.map(([k]) => `${k} = ?`).join(', ');
  const values = entries.map(([, v]) => v);

  db.prepare(`UPDATE points SET ${setClauses}, updated_at = datetime('now') WHERE id = ?`)
    .run(...values, pointId);

  return getPoint(db, pointId);
}

/** Delete a point and all descendants (cascade). */
export function deletePoint(db: Database.Database, pointId: string): void {
  db.prepare('DELETE FROM points WHERE id = ?').run(pointId);
}

/** Reorder a point to a new index within its siblings. */
export function reorderPoint(db: Database.Database, pointId: string, newIdx: number): void {
  const point = getPoint(db, pointId);
  if (!point) return;

  const oldIdx = point.idx;
  if (oldIdx === newIdx) return;

  if (newIdx > oldIdx) {
    // Moving down: shift others up
    db.prepare(
      `UPDATE points SET idx = idx - 1 WHERE parent_id IS ? AND project_id = ? AND idx > ? AND idx <= ?`
    ).run(point.parent_id, point.project_id, oldIdx, newIdx);
  } else {
    // Moving up: shift others down
    db.prepare(
      `UPDATE points SET idx = idx + 1 WHERE parent_id IS ? AND project_id = ? AND idx >= ? AND idx < ?`
    ).run(point.parent_id, point.project_id, newIdx, oldIdx);
  }

  db.prepare(`UPDATE points SET idx = ?, updated_at = datetime('now') WHERE id = ?`)
    .run(newIdx, pointId);
}

/** Signal a point (CLR-022). */
export function signalPoint(db: Database.Database, pointId: string, reason?: string): void {
  db.prepare(`UPDATE points SET signaled = 1, updated_at = datetime('now') WHERE id = ?`).run(pointId);
  db.prepare(`INSERT INTO signal_log (point_id, action, reason) VALUES (?, 'SIGNAL', ?)`).run(pointId, reason ?? null);
}

/** Unsignal a point. */
export function unsignalPoint(db: Database.Database, pointId: string, reason?: string): void {
  db.prepare(`UPDATE points SET signaled = 0, updated_at = datetime('now') WHERE id = ?`).run(pointId);
  db.prepare(`INSERT INTO signal_log (point_id, action, reason) VALUES (?, 'UNSIGNAL', ?)`).run(pointId, reason ?? null);
}

/** Get signal history for a point. */
export function getSignalLog(db: Database.Database, pointId: string) {
  return db.prepare('SELECT * FROM signal_log WHERE point_id = ? ORDER BY created_at DESC').all(pointId);
}

/** Get the full ancestor chain for a point (for breadcrumb). */
export function getAncestorChain(db: Database.Database, pointId: string): PointRow[] {
  const chain: PointRow[] = [];
  let current = getPoint(db, pointId);
  while (current) {
    chain.unshift(current);
    if (!current.parent_id) break;
    current = getPoint(db, current.parent_id);
  }
  return chain;
}
